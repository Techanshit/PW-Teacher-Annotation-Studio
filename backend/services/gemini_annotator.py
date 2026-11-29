import json
import os
import re
from typing import List, Tuple

import numpy as np
import requests
from google import genai
from google.genai import types
from PIL import Image

from models import AnnotationItem, AnnotationType, TranscriptSegment

SYSTEM_INSTRUCTION = """You are an expert educational AI tutor and digital whiteboard designer.
Your mission is to inspect ANY educational question slide/image and a teacher's timestamped audio transcript across any subject (Mathematics, Physics, Chemistry, Biology, etc.), and generate clean, highly accurate, digital-pen annotations perfectly synchronized with the teacher's voice.

COORDINATE SYSTEM:
- All coordinates (x, y, width, height, x2, y2) are percentages from 0.0 to 100.0 relative to the question image.
- (0, 0) is top-left; (100, 100) is bottom-right.

WHAT TO WRITE (CONCISE, IMPORTANT EDUCATIONAL POINTS ONLY):
1. Write ONLY the essential pedagogical points that a teacher writes on a blackboard:
   - Given parameters / key terms (e.g., "Given: u = 20 m/s, theta = 30 deg")
   - Core governing formula / definition / principle
   - Key mathematical calculation, chemical equation, or logical deduction steps
   - Final result / conclusion
2. If the printed question has multiple choice options (A, B, C, D) and the teacher identifies the correct option:
   - Add a `circle` or `highlight` directly around that option's coordinates on the printed slide!
3. Do NOT write unnecessary conversational filler ("okay students", "look here"). Keep the board organized, crisp, and readable.

EXACT AUDIO-TO-PEN SYNCHRONIZATION (CRITICAL):
- Read the word timestamps `word(start-end)` in the transcript.
- For each annotation:
  * `startTime`: The exact second the teacher starts explaining that particular point or formula.
  * `endTime`: The exact second the teacher completes explaining that step!
- The digital pen stylus animates smoothly across that duration as the teacher speaks.

LAYOUT & SPACING RULES:
- Carefully analyze where the printed question, text, or diagram is located on the image.
- Place all new written equations and notes strictly in the blank workspace (usually the right 45-50% or bottom half) so they NEVER overlap printed text.
- Stack formulas vertically with 7-9% vertical spacing so lines never collide.
- Use `type: "equation"` for mathematical/scientific formulas (valid KaTeX LaTeX syntax, without $ or $$ delimiters).
- Use `type: "text"` for plain text notes and headings.
- Use `type: "circle"` to circle correct options on the slide.
- Use `type: "highlight"` or `type: "underline"` to mark important printed keywords.
- Colors:
  * Blue "#1d4ed8" for formulas and primary steps
  * Teal "#0f766e" for given data and definitions
  * Purple "#7c3aed" for secondary calculations/intermediate steps
  * Green "#16a34a" or "#15803d" for final answer and correct option
"""


def _strip_latex_delimiters(latex: str) -> str:
    s = latex.strip()
    if s.startswith("$$") and s.endswith("$$") and len(s) > 4:
        s = s[2:-2].strip()
    elif s.startswith("$") and s.endswith("$") and len(s) > 2:
        s = s[1:-1].strip()
    return s


def _sanitize_svg_content(svg_inner: str) -> str:
    allowed = re.findall(
        r"<(?:line|path|circle|rect|polygon|polyline|text)\b[^>]*(?:/>|>[^<]*</text>)",
        svg_inner,
        flags=re.IGNORECASE,
    )
    return "".join(allowed) if allowed else svg_inner


def _analyze_image_whitespace(image_path: str) -> str:
    """Find the largest contiguous blank rectangle in 0-100% coordinates for LLM layout guidance."""
    try:
        with Image.open(image_path).convert("L") as gray:
            arr = np.asarray(gray)
        h, w = arr.shape
        dark = arr < 125

        rows, cols = 20, 20
        occ = np.zeros((rows, cols), dtype=bool)
        for r in range(rows):
            for c in range(cols):
                cell = dark[int(r * h / rows) : int((r + 1) * h / rows), int(c * w / cols) : int((c + 1) * w / cols)]
                occ[r, c] = cell.mean() > 0.005

        heights = [0] * cols
        best_area = 0
        best_rect = (52, 15, 96, 88)

        for r in range(rows):
            for c in range(cols):
                heights[c] = 0 if occ[r, c] else heights[c] + 1
            stack: list[int] = []
            for c in range(cols + 1):
                cur_h = heights[c] if c < cols else 0
                while stack and heights[stack[-1]] > cur_h:
                    height_cells = heights[stack.pop()]
                    left_c = stack[-1] + 1 if stack else 0
                    width_cells = c - left_c
                    area = height_cells * width_cells
                    if area > best_area and width_cells >= 5 and height_cells >= 4:
                        best_area = area
                        best_rect = (
                            left_c * 5 + 2,
                            (r - height_cells + 1) * 5 + 2,
                            c * 5 - 2,
                            (r + 1) * 5 - 2,
                        )
                stack.append(c)

        x1, y1, x2, y2 = best_rect
        return (
            f"RECOMMENDED BLANK WRITING AREA: x={x1}% to {x2}%, y={y1}% to {y2}%. "
            f"Place all new equations and text strictly within this blank region."
        )
    except Exception:
        return "Place equations and notes on the right side of the slide (x=52% to 96%) without overlapping printed text."


DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"


def _get_gemini_model() -> str:
    m = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    if not m or m == "gemini-2.5-flash":
        return DEFAULT_GEMINI_MODEL
    return m


def _format_gemini_error(e: Exception, model_name: str) -> str:
    msg = str(e)
    lower = msg.lower()
    if "api_key_invalid" in lower or "api key not valid" in lower or "401" in lower or "403" in lower or "permission_denied" in lower:
        return "Invalid Gemini API key. Please verify your key in Google AI Studio and update it in AI Settings."
    if "404" in lower or "not_found" in lower or "not found" in lower or "no longer available" in lower:
        return f"Gemini model '{model_name}' is unavailable or not found. Verify GEMINI_MODEL in backend/.env."
    if "429" in lower or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return "Gemini API quota or rate limit exceeded. Please wait a moment, check your billing, or switch to Groq."
    if "connect" in lower or "timeout" in lower or "nodename" in lower:
        return "Network error connecting to Gemini API. Please check your internet connection."
    return f"Gemini API error ({model_name}): {msg[:250]}"


def validate_api_key(provider: str, api_key: str) -> Tuple[bool, str]:
    """Test and validate an API key with a small health request."""
    key = api_key.strip()
    if not key:
        return False, "API key cannot be empty."

    provider = provider.lower().strip()
    if provider == "groq" or key.startswith("gsk_"):
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 5,
                },
                timeout=12,
            )
            if resp.ok:
                return True, "Groq API key verified successfully!"
            err_data = resp.json().get("error", {})
            return False, f"Groq error: {err_data.get('message', resp.text[:150])}"
        except Exception as e:
            return False, f"Could not reach Groq API: {e}"

    # Default to Gemini
    model_name = _get_gemini_model()
    try:
        client = genai.Client(api_key=key)
        resp = client.models.generate_content(
            model=model_name,
            contents="ping",
        )
        if resp and resp.text:
            return True, f"Google Gemini API key verified successfully ({model_name})!"
        return True, f"Google Gemini API key verified ({model_name})!"
    except Exception as e:
        return False, _format_gemini_error(e, model_name)


def _call_groq(user_prompt: str, api_key: str) -> str:
    model_name = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    payload = {
        "model": model_name,
        "temperature": 0.2,
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_INSTRUCTION},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers=headers,
        json=payload,
        timeout=90,
    )
    if resp.status_code == 400 and "json_validate_failed" in resp.text:
        payload.pop("response_format", None)
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=90,
        )
    if not resp.ok:
        raise RuntimeError(f"Groq API error ({resp.status_code}): {resp.text[:300]}")
    data = resp.json()
    return (data["choices"][0]["message"]["content"] or "").strip()


def _call_gemini(
    image_path: str,
    image_mime: str,
    user_prompt: str,
    api_key: str,
) -> str:
    model_name = _get_gemini_model()
    client = genai.Client(api_key=api_key)
    with open(image_path, "rb") as f:
        image_bytes = f.read()

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=image_mime),
                user_prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        return (response.text or "").strip()
    except Exception as e:
        raise RuntimeError(_format_gemini_error(e, model_name)) from e


def generate_annotations(
    image_path: str,
    image_mime: str,
    image_width: int,
    image_height: int,
    audio_duration: float,
    transcript: List[TranscriptSegment],
    api_key_override: str | None = None,
    preferred_provider: str | None = None,
) -> Tuple[List[AnnotationItem], str]:
    """Generate dynamic educational annotations from actual slide image and Whisper transcript."""
    override = (api_key_override or "").strip()
    gemini_env = os.getenv("GEMINI_API_KEY", "").strip()
    groq_env = os.getenv("GROQ_API_KEY", "").strip()

    # Determine which key and provider to use
    api_key = ""
    is_groq = False

    if override:
        api_key = override
        is_groq = override.startswith("gsk_") or (preferred_provider == "groq")
    elif (preferred_provider == "groq" and groq_env and groq_env != "your_groq_api_key_here"):
        api_key = groq_env
        is_groq = True
    elif gemini_env and gemini_env != "your_gemini_api_key_here":
        api_key = gemini_env
        is_groq = False
    elif groq_env and groq_env != "your_groq_api_key_here":
        api_key = groq_env
        is_groq = True

    if not api_key:
        raise ValueError(
            "AI API Key Required: Please provide a Gemini API Key (recommended, free at Google AI Studio) "
            "or Groq API Key to analyze this question slide and generate synchronized whiteboard annotations."
        )

    # Format transcript with word-level timestamps
    transcript_lines_list = []
    for seg in transcript:
        if seg.words:
            words_str = " ".join(f"{w.word}({w.start:.2f}-{w.end:.2f})" for w in seg.words)
            transcript_lines_list.append(f"[{seg.start:.2f}s - {seg.end:.2f}s] {seg.text}\n  Words: {words_str}")
        else:
            transcript_lines_list.append(f"[{seg.start:.2f}s - {seg.end:.2f}s] {seg.text}")
    transcript_lines = "\n".join(transcript_lines_list)

    layout_hint = _analyze_image_whitespace(image_path)
    layout_block = f"\nIMAGE LAYOUT ANALYSIS:\n{layout_hint}\n"

    user_prompt = f"""Analyze this educational slide image ({image_width}x{image_height}px) and the teacher's timestamped audio transcript (total duration: {audio_duration:.2f}s).
{layout_block}
TEACHER TRANSCRIPT:
{transcript_lines}

TASKS:
1. Examine the slide: What is the subject and topic? Where is the printed question located?
2. Examine the teacher's explanation: What are the key mathematical formulas, chemical equations, given values, intermediate steps, and final answer?
3. Generate synchronized annotations that appear in real time as the teacher speaks each step.
4. If there is a final answer or selected option (e.g. Option A/B/C/D), circle it on the slide or highlight it at the exact moment the teacher says it!

Output JSON with this exact schema:
{{
  "layout_notes": "Brief explanation of slide layout and subject topic.",
  "annotations": [
    {{
      "id": "ann_1",
      "type": "equation" | "text" | "highlight" | "underline" | "arrow" | "circle" | "diagram",
      "content": "LaTeX formula (without $ delimiters) if equation; plain text if text; empty string for circle/highlight/underline/arrow",
      "x": 55.0,
      "y": 18.0,
      "width": 38.0,
      "height": 6.5,
      "x2": null,
      "y2": null,
      "startTime": 1.2,
      "endTime": 3.8,
      "color": "#1d4ed8",
      "fontSize": 22,
      "strokeWidth": 3,
      "stepLabel": "Step 1: Formula"
    }}
  ]
}}"""

    if is_groq:
        raw_text = _call_groq(user_prompt, api_key)
    else:
        raw_text = _call_gemini(image_path, image_mime, user_prompt, api_key)

    if not raw_text:
        raise RuntimeError("The AI model returned an empty response. Please verify the prompt and API key.")

    start_idx = raw_text.find("{")
    end_idx = raw_text.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        raw_text = raw_text[start_idx : end_idx + 1]

    data = json.loads(raw_text)
    layout_notes = str(data.get("layout_notes", ""))
    raw_annotations = data.get("annotations", [])

    cleaned: List[AnnotationItem] = []
    for idx, item in enumerate(raw_annotations):
        try:
            ann_type = AnnotationType(str(item.get("type", "text")).lower())
            content = str(item.get("content", "") or "")
            if ann_type == AnnotationType.TEXT and any(token in content for token in ["\\frac", "\\sqrt", "\\int", "\\sum", "d =", "x^", "y^", "u ="]):
                ann_type = AnnotationType.EQUATION
            if ann_type == AnnotationType.EQUATION:
                content = _strip_latex_delimiters(content)
            elif ann_type == AnnotationType.DIAGRAM:
                content = _sanitize_svg_content(content)

            x = max(0.0, min(98.0, float(item.get("x", 54.0))))
            y = max(0.0, min(98.0, float(item.get("y", 18.0 + idx * 8.0))))
            width = item.get("width")
            height = item.get("height")
            x2 = item.get("x2")
            y2 = item.get("y2")

            start_t = max(0.0, min(max(0.0, audio_duration - 0.5), float(item.get("startTime", 0.0))))
            end_t = float(item.get("endTime", start_t + 2.0))
            if end_t <= start_t:
                end_t = min(audio_duration, start_t + 1.5)
            end_t = min(audio_duration, end_t)
            if end_t <= start_t:
                start_t = max(0.0, end_t - 0.5)

            cleaned.append(
                AnnotationItem(
                    id=str(item.get("id") or f"ann_{idx + 1}"),
                    type=ann_type,
                    content=content,
                    x=round(x, 2),
                    y=round(y, 2),
                    width=round(max(1.0, min(100.0, float(width))), 2) if width is not None else 32.0,
                    height=round(max(1.0, min(100.0, float(height))), 2) if height is not None else 6.0,
                    x2=round(max(0.0, min(100.0, float(x2))), 2) if x2 is not None else None,
                    y2=round(max(0.0, min(100.0, float(y2))), 2) if y2 is not None else None,
                    startTime=round(start_t, 2),
                    endTime=round(end_t, 2),
                    color=str(item.get("color") or "#1d4ed8"),
                    fontSize=max(12.0, min(64.0, float(item.get("fontSize") or 22.0))),
                    strokeWidth=max(1.5, min(16.0, float(item.get("strokeWidth") or 3.0))),
                    stepLabel=item.get("stepLabel") or f"Step {idx + 1}",
                )
            )
        except Exception:
            continue

    cleaned.sort(key=lambda a: a.startTime)
    return cleaned, layout_notes
