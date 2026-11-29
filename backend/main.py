import asyncio
import json
import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pw_studio.api")

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

from models import (
    ExportRequest,
    ExportResponse,
    ProcessResponse,
    SettingsRequest,
    SettingsResponse,
    ValidateKeyRequest,
    ValidateKeyResponse,
)
from services.gemini_annotator import generate_annotations, validate_api_key
from services.transcriber import transcribe_audio
from services.video_renderer import render_video

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

JOBS_DIR = BASE_DIR / "jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="PW Teacher Annotation Generator API", version="1.0.0")

DEFAULT_ALLOWED_ORIGINS = [
    "https://techanshit.github.io",
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
]
extra_origins = [
    o.strip().rstrip("/")
    for o in os.getenv("ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]
ALLOWED_ORIGINS = list(dict.fromkeys(DEFAULT_ALLOWED_ORIGINS + extra_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/jobs", StaticFiles(directory=str(JOBS_DIR)), name="jobs")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": f"Server error ({type(exc).__name__}): {str(exc)[:250]}"},
    )

ALLOWED_IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".webm"}


@app.get("/api/health")
def health_check():
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    llm_ok = bool(
        (gemini_key and gemini_key != "your_gemini_api_key_here")
        or (groq_key and groq_key != "your_groq_api_key_here")
    )
    ffmpeg_ok = shutil.which("ffmpeg") is not None or os.path.exists("/opt/homebrew/bin/ffmpeg")
    return {
        "status": "ok",
        "gemini_configured": llm_ok,
        "ffmpeg_available": True,  # PyAV built-in H.264 & AAC video export supported
        "ffmpeg_cli": ffmpeg_ok,
        "whisper_model": os.getenv("WHISPER_MODEL", "base"),
        "has_demo": (JOBS_DIR / "demo" / "job.json").exists(),
    }


@app.get("/api/demo", response_model=ProcessResponse)
def get_demo_materials():
    demo_job_path = JOBS_DIR / "demo" / "job.json"
    if not demo_job_path.exists():
        raise HTTPException(status_code=404, detail="Demo job materials not found on server.")
    meta = json.loads(demo_job_path.read_text(encoding="utf-8"))
    return ProcessResponse(
        job_id="demo",
        image_url="/jobs/demo/question.png",
        audio_url="/jobs/demo/audio.wav",
        image_width=meta.get("image_width", 1280),
        image_height=meta.get("image_height", 720),
        audio_duration=meta.get("audio_duration", 16.0),
        transcript=meta.get("transcript", []),
        full_transcript=meta.get("full_transcript", ""),
        annotations=meta.get("annotations", []),
        layout_notes=meta.get("layout_notes", "Physics Wallah Kinematics Sample Question"),
    )


@app.get("/api/job/{job_id}", response_model=ProcessResponse)
def get_existing_job(job_id: str):
    job_dir = JOBS_DIR / job_id
    job_meta_path = job_dir / "job.json"
    if not job_meta_path.exists():
        raise HTTPException(status_code=404, detail="Job not found.")
    meta = json.loads(job_meta_path.read_text(encoding="utf-8"))
    return ProcessResponse(
        job_id=job_id,
        image_url=f"/jobs/{job_id}/{meta['image_filename']}",
        audio_url=f"/jobs/{job_id}/{meta['audio_filename']}",
        image_width=meta.get("image_width", 1280),
        image_height=meta.get("image_height", 720),
        audio_duration=meta.get("audio_duration", 10.0),
        transcript=meta.get("transcript", []),
        full_transcript=meta.get("full_transcript", ""),
        annotations=meta.get("annotations", []),
        layout_notes=meta.get("layout_notes", ""),
    )


def _is_key_set(val: str, placeholder: str) -> bool:
    v = (val or "").strip()
    return bool(v and v != placeholder)


def _update_env_file(updates: dict[str, str]):
    env_path = BASE_DIR / ".env"
    lines = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    existing = {}
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            existing[k.strip()] = v.strip()
    for k, v in updates.items():
        existing[k] = v
        os.environ[k] = v
    new_lines = [f"{k}={v}" for k, v in existing.items()]
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


@app.get("/api/settings", response_model=SettingsResponse)
def get_settings():
    gem_ok = _is_key_set(os.getenv("GEMINI_API_KEY", ""), "your_gemini_api_key_here")
    groq_ok = _is_key_set(os.getenv("GROQ_API_KEY", ""), "your_groq_api_key_here")
    default_active = "gemini" if gem_ok else ("groq" if groq_ok else "gemini")
    active = os.getenv("ACTIVE_AI_PROVIDER", "").strip().lower()
    if active not in {"gemini", "groq"} or (active == "gemini" and not gem_ok and groq_ok) or (active == "groq" and not groq_ok and gem_ok):
        active = default_active
    return SettingsResponse(
        gemini_configured=gem_ok,
        groq_configured=groq_ok,
        active_provider=active,
        message="AI configuration loaded.",
    )


@app.post("/api/validate-key", response_model=ValidateKeyResponse)
async def validate_key_endpoint(req: ValidateKeyRequest):
    try:
        valid, msg = await asyncio.to_thread(validate_api_key, req.provider, req.api_key)
        return ValidateKeyResponse(valid=valid, provider=req.provider, message=msg)
    except Exception as e:
        return ValidateKeyResponse(valid=False, provider=req.provider, message=f"Validation error: {e}")


@app.post("/api/settings", response_model=SettingsResponse)
async def save_settings(req: SettingsRequest):
    try:
        key = req.api_key.strip()
        provider = req.provider.lower().strip()
        if provider not in {"gemini", "groq"}:
            raise HTTPException(status_code=400, detail="Provider must be 'gemini' or 'groq'.")

        if key:
            valid, msg = await asyncio.to_thread(validate_api_key, provider, key)
            if not valid:
                raise HTTPException(status_code=400, detail=msg)
            if provider == "gemini":
                _update_env_file({"GEMINI_API_KEY": key, "ACTIVE_AI_PROVIDER": "gemini"})
            else:
                _update_env_file({"GROQ_API_KEY": key, "ACTIVE_AI_PROVIDER": "groq"})
        else:
            _update_env_file({"ACTIVE_AI_PROVIDER": provider})

        gem_ok = _is_key_set(os.getenv("GEMINI_API_KEY", ""), "your_gemini_api_key_here")
        groq_ok = _is_key_set(os.getenv("GROQ_API_KEY", ""), "your_groq_api_key_here")
        return SettingsResponse(
            gemini_configured=gem_ok,
            groq_configured=groq_ok,
            active_provider=provider,
            message=f"{provider.capitalize()} configuration verified and saved securely.",
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save settings: {e}")


@app.post("/api/process", response_model=ProcessResponse)
async def process_upload(
    image: UploadFile = File(...),
    audio: UploadFile = File(...),
    gemini_api_key: Optional[str] = Form(default=None),
    provider: Optional[str] = Form(default=None),
):
    img_ext = Path(image.filename or "question.png").suffix.lower()
    if img_ext not in {".png", ".jpg", ".jpeg"} and image.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Question image must be PNG or JPG.")

    aud_ext = Path(audio.filename or "audio.mp3").suffix.lower()
    if aud_ext not in ALLOWED_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail="Audio must be MP3, WAV, M4A, or OGG.")

    job_id = uuid.uuid4().hex[:12]
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    image_filename = f"question{img_ext if img_ext in {'.png', '.jpg', '.jpeg'} else '.png'}"
    audio_filename = f"audio{aud_ext}"
    image_path = job_dir / image_filename
    audio_path = job_dir / audio_filename

    try:
        with open(image_path, "wb") as f:
            shutil.copyfileobj(image.file, f)
        with open(audio_path, "wb") as f:
            shutil.copyfileobj(audio.file, f)

        with Image.open(image_path) as img:
            image_width, image_height = img.size

        image_mime = "image/png" if image_filename.endswith(".png") else "image/jpeg"
        chosen_provider = provider or os.getenv("ACTIVE_AI_PROVIDER", "gemini")
        logger.info(
            "[process] job=%s image=%dx%d audio=%s provider=%s",
            job_id,
            image_width,
            image_height,
            audio_filename,
            chosen_provider,
        )

        transcript, full_transcript, audio_duration = await asyncio.to_thread(
            transcribe_audio, str(audio_path)
        )
        logger.info("[process] job=%s transcribed duration=%.2fs segments=%d", job_id, audio_duration, len(transcript))

        annotations, layout_notes = await asyncio.to_thread(
            generate_annotations,
            image_path=str(image_path),
            image_mime=image_mime,
            image_width=image_width,
            image_height=image_height,
            audio_duration=audio_duration,
            transcript=transcript,
            api_key_override=gemini_api_key,
            preferred_provider=chosen_provider,
        )
        logger.info("[process] job=%s generated %d annotations", job_id, len(annotations))

        job_meta = {
            "job_id": job_id,
            "image_path": str(image_path),
            "audio_path": str(audio_path),
            "image_filename": image_filename,
            "audio_filename": audio_filename,
            "image_width": image_width,
            "image_height": image_height,
            "audio_duration": audio_duration,
            "transcript": [t.model_dump() for t in transcript],
            "full_transcript": full_transcript,
            "annotations": [a.model_dump() for a in annotations],
            "layout_notes": layout_notes,
        }
        (job_dir / "job.json").write_text(json.dumps(job_meta, indent=2), encoding="utf-8")

        return ProcessResponse(
            job_id=job_id,
            image_url=f"/jobs/{job_id}/{image_filename}",
            audio_url=f"/jobs/{job_id}/{audio_filename}",
            image_width=image_width,
            image_height=image_height,
            audio_duration=audio_duration,
            transcript=transcript,
            full_transcript=full_transcript,
            annotations=annotations,
            layout_notes=layout_notes,
        )
    except ValueError as e:
        logger.warning("[process] job=%s validation error: %s", job_id, e)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("[process] job=%s failed unexpectedly", job_id)
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.post("/api/export", response_model=ExportResponse)
async def export_video(req: ExportRequest):
    job_dir = JOBS_DIR / req.job_id
    job_meta_path = job_dir / "job.json"
    if not job_meta_path.exists():
        raise HTTPException(status_code=404, detail="Job not found. Please upload and process files first.")

    meta = json.loads(job_meta_path.read_text(encoding="utf-8"))
    output_filename = "annotated_lesson.mp4"
    output_path = job_dir / output_filename

    try:
        file_size = await render_video(
            image_path=meta["image_path"],
            audio_path=meta["audio_path"],
            output_path=str(output_path),
            annotations=req.annotations,
            duration=float(meta["audio_duration"]),
            fps=req.fps,
        )
        return ExportResponse(
            video_url=f"/jobs/{req.job_id}/{output_filename}",
            duration=float(meta["audio_duration"]),
            file_size_bytes=file_size,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Video export failed: {e}")
