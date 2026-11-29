# PW Teacher Annotation Generator

An AI-powered Teacher Annotation Generator that takes a question image (PNG/JPG) and a teacher's audio explanation (MP3/WAV), transcribes the audio with **Whisper**, generates synchronized handwriting-style annotations using **Gemini**, lets you preview and edit them in **React + KaTeX**, and exports a final **MP4** video with **FFmpeg**.

## Project Structure

- `backend/` — Python + FastAPI server
  - `main.py` — API endpoints (`/api/health`, `/api/process`, `/api/export`)
  - `models.py` — Pydantic schemas for annotations and responses
  - `services/transcriber.py` — `faster-whisper` transcription with timestamps
  - `services/gemini_annotator.py` — Gemini multimodal layout & annotation generation
  - `services/video_renderer.py` — Progressive handwriting animation + KaTeX rendering + FFmpeg MP4 muxing
  - `requirements.txt` — Python dependencies
  - `.env.example` — Environment configuration template
- `frontend/` — React + TypeScript + Tailwind CSS + Vite + KaTeX
  - **Upload**: Upload question image and teacher audio
  - **Preview & Edit**: Synchronized audio playback, draggable/editable annotations, and Whisper transcript
  - **Export**: Render and download the final MP4 video

## Setup Instructions

### 1. Prerequisites

- Python 3.12+
- Node.js 18+
- FFmpeg (`brew install ffmpeg` on macOS)
- Google Chrome (or Playwright Chromium)

### 2. Backend Setup

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` and set your `GEMINI_API_KEY`:

```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-3.8-flash
WHISPER_MODEL=base
WHISPER_DEVICE=cpu
```

Start the FastAPI server:

```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Frontend Setup

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.
