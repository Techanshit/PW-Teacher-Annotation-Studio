import os
import shutil
import subprocess
from functools import lru_cache
from typing import List, Tuple

import av
import numpy as np
from faster_whisper import WhisperModel

from models import TranscriptSegment, WordTimestamp


@lru_cache(maxsize=2)
def _get_whisper_model(model_size: str, device: str) -> WhisperModel:
    compute_type = "int8" if device == "cpu" else "auto"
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


def transcribe_audio(audio_path: str) -> Tuple[List[TranscriptSegment], str, float]:
    """Transcribe audio file using faster-whisper and return timestamped segments."""
    model_size = os.getenv("WHISPER_MODEL", "base")
    device = os.getenv("WHISPER_DEVICE", "cpu")

    audio_array = _decode_audio(audio_path, sample_rate=16000)
    duration = len(audio_array) / 16000.0
    if duration <= 0.0:
        duration = get_audio_duration(audio_path)

    try:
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
    except Exception as e:
        err_msg = str(e)
        if "huggingface" in err_msg.lower() or "connecterror" in err_msg.lower():
            raise RuntimeError(
                f"Whisper speech recognition model '{model_size}' could not be downloaded from HuggingFace. "
                "Please check your internet connection or try the demo mode."
            ) from e
        raise e
