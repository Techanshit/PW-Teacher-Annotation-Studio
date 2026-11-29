import logging
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple

import av
import numpy as np
import requests
from faster_whisper import WhisperModel

from models import TranscriptSegment, WordTimestamp

logger = logging.getLogger("pw_studio.transcriber")


@lru_cache(maxsize=1)
def _get_whisper_model(model_size: str, device: str) -> WhisperModel:
    compute_type = "int8" if device == "cpu" else "auto"
    logger.info("Loading local faster-whisper model=%s device=%s compute_type=%s", model_size, device, compute_type)
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def get_audio_duration(audio_path: str) -> float:
    """Get exact audio duration in seconds using PyAV or ffprobe."""
    try:
        with av.open(audio_path) as container:
            if container.duration is not None:
                return round(float(container.duration) / av.time_base, 2)
            if container.streams.audio:
                stream = container.streams.audio[0]
                if stream.duration is not None and stream.time_base is not None:
                    return round(float(stream.duration * stream.time_base), 2)
    except Exception:
        pass

    ffprobe_bin = shutil.which("ffprobe") or (
        "/opt/homebrew/bin/ffprobe" if os.path.exists("/opt/homebrew/bin/ffprobe") else None
    )
    if ffprobe_bin:
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            audio_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return round(float(result.stdout.strip()), 2)

    return 0.0


def _decode_audio(audio_path: str, sample_rate: int = 16000) -> np.ndarray:
    """Decode any audio file to 16kHz mono float32 numpy array via PyAV or FFmpeg."""
    try:
        with av.open(audio_path) as container:
            if container.streams.audio:
                resampler = av.AudioResampler(
                    format="fltp",
                    layout="mono",
                    rate=sample_rate,
                )
                frames = []
                for frame in container.decode(audio=0):
                    for rf in resampler.resample(frame):
                        frames.append(rf.to_ndarray())
                if frames:
                    arr = np.concatenate(frames, axis=1).squeeze(0)
                    return arr.astype(np.float32)
    except Exception:
        pass

    ffmpeg_bin = shutil.which("ffmpeg") or (
        "/opt/homebrew/bin/ffmpeg" if os.path.exists("/opt/homebrew/bin/ffmpeg") else None
    )
    if ffmpeg_bin:
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-threads",
            "0",
            "-i",
            audio_path,
            "-f",
            "f32le",
            "-ac",
            "1",
            "-acodec",
            "pcm_f32le",
            "-ar",
            str(sample_rate),
            "-",
        ]
        result = subprocess.run(cmd, capture_output=True, check=True)
        return np.frombuffer(result.stdout, dtype=np.float32).copy()

    raise RuntimeError(
        "Could not decode audio. Neither PyAV nor FFmpeg CLI could read the audio file."
    )


def _transcribe_with_groq(audio_path: str, groq_key: str) -> Tuple[List[TranscriptSegment], str, float]:
    """Transcribe audio via Groq hosted Whisper (whisper-large-v3-turbo) with zero local RAM overhead."""
    logger.info("Transcribing audio using Groq Whisper API (whisper-large-v3-turbo)")
    ext = Path(audio_path).suffix.lower()
    mime_map = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".ogg": "audio/ogg",
        ".webm": "audio/webm",
    }
    mime = mime_map.get(ext, "application/octet-stream")

    with open(audio_path, "rb") as f:
        resp = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {groq_key}"},
            files={"file": (Path(audio_path).name, f, mime)},
            data=[
                ("model", "whisper-large-v3-turbo"),
                ("response_format", "verbose_json"),
                ("timestamp_granularities[]", "segment"),
                ("timestamp_granularities[]", "word"),
            ],
            timeout=90,
        )

    if not resp.ok:
        raise RuntimeError(f"Groq Whisper API error ({resp.status_code}): {resp.text[:250]}")

    data = resp.json()
    duration = float(data.get("duration") or 0.0)
    if duration <= 0.0:
        duration = get_audio_duration(audio_path)

    raw_words = [
        WordTimestamp(
            start=round(float(w.get("start", 0.0)), 2),
            end=round(float(w.get("end", 0.0)), 2),
            word=str(w.get("word", "")).strip(),
        )
        for w in (data.get("words") or [])
        if str(w.get("word", "")).strip()
    ]

    segments: List[TranscriptSegment] = []
    texts: List[str] = []
    for seg in (data.get("segments") or []):
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        s_start = round(float(seg.get("start", 0.0)), 2)
        s_end = round(float(seg.get("end", 0.0)), 2)
        seg_words = [w for w in raw_words if w.start >= s_start - 0.05 and w.end <= s_end + 0.05]
        segments.append(
            TranscriptSegment(
                start=s_start,
                end=s_end,
                text=text,
                words=seg_words,
            )
        )
        texts.append(text)

    full_text = str(data.get("text") or " ".join(texts)).strip()
    if not segments:
        segments.append(
            TranscriptSegment(
                start=0.0,
                end=round(duration, 2),
                text=full_text or "(No speech detected)",
                words=raw_words,
            )
        )

    return segments, full_text, round(duration, 2)


def _transcribe_local_whisper(audio_path: str) -> Tuple[List[TranscriptSegment], str, float]:
    """Transcribe audio locally using faster-whisper."""
    is_render = bool(os.getenv("RENDER"))
    default_model = "tiny" if is_render else "base"
    model_size = os.getenv("WHISPER_MODEL", default_model).strip() or default_model
    if is_render and model_size in {"base", "small", "medium", "large", "large-v3"}:
        logger.warning("Overriding Whisper model '%s' to 'tiny' on Render free tier to prevent OOM.", model_size)
        model_size = "tiny"

    device = os.getenv("WHISPER_DEVICE", "cpu")
    audio_array = _decode_audio(audio_path, sample_rate=16000)
    duration = len(audio_array) / 16000.0
    if duration <= 0.0:
        duration = get_audio_duration(audio_path)

    model = _get_whisper_model(model_size, device)
    segments_iter, _info = model.transcribe(
        audio_array,
        beam_size=5,
        vad_filter=True,
        word_timestamps=True,
    )

    segments: List[TranscriptSegment] = []
    texts: List[str] = []

    for seg in segments_iter:
        text = seg.text.strip()
        if not text:
            continue
        word_items = [
            WordTimestamp(
                start=round(float(w.start), 2),
                end=round(float(w.end), 2),
                word=w.word.strip(),
            )
            for w in (getattr(seg, "words", None) or [])
            if w.word and w.word.strip()
        ]
        segments.append(
            TranscriptSegment(
                start=round(float(seg.start), 2),
                end=round(float(seg.end), 2),
                text=text,
                words=word_items,
            )
        )
        texts.append(text)

    full_text = " ".join(texts).strip()
    if not segments and full_text == "":
        segments.append(TranscriptSegment(start=0.0, end=round(duration, 2), text="(No speech detected)"))

    return segments, full_text, round(duration, 2)


def transcribe_audio(audio_path: str) -> Tuple[List[TranscriptSegment], str, float]:
    """Transcribe audio reliably: uses Groq Whisper on low-memory cloud when available, with local faster-whisper."""
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    has_groq = bool(groq_key and groq_key != "your_groq_api_key_here")
    is_render = bool(os.getenv("RENDER"))

    # On Render (512MB RAM), prefer Groq Whisper first so we never OOM the worker
    if is_render and has_groq:
        try:
            return _transcribe_with_groq(audio_path, groq_key)
        except Exception as e:
            logger.exception("Groq Whisper failed on Render; falling back to local faster-whisper: %s", e)

    try:
        return _transcribe_local_whisper(audio_path)
    except Exception as local_err:
        logger.exception("Local faster-whisper transcription failed: %s", local_err)
        if has_groq:
            logger.info("Attempting Groq Whisper fallback after local Whisper failure...")
            return _transcribe_with_groq(audio_path, groq_key)
        err_msg = str(local_err)
        if "huggingface" in err_msg.lower() or "connecterror" in err_msg.lower():
            raise RuntimeError(
                "Local Whisper model could not be downloaded and no GROQ_API_KEY fallback is configured."
            ) from local_err
        raise local_err
