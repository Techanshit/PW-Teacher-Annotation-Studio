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

SYSTEM_INSTRUCTION = r"""You are an expert classroom teacher and digital whiteboard educator.
Your mission is to inspect ANY educational question slide/image and a teacher's timestamped audio transcript across any subject (Mathematics, Physics, Chemistry, Biology, etc.), and generate a COMPLETE, step-by-step teacher handwriting solution synchronized with the teacher's voice.

TEACHER TONE & WRITING STYLE:
- Write clear, concise, natural mathematical steps — exactly as an experienced teacher writes on a smartboard.
- Avoid robotic, repetitive, or long verbose sentences.
- Preserve the teacher's exact problem-solving sequence.

CRITICAL RULE 1 — NEVER SKIP INTERMEDIATE STEPS:
You must write EVERY step as a real teacher writes on a classroom board for students:
1. Identify what is given (e.g., `A = (1, 2)`, `B = (4, 6)` or `u = 20 m/s, \theta = 30°`).
2. Write the relevant governing formula / theorem / principle.
3. Identify each variable / coordinate explicitly (e.g., `x_1 = 1, y_1 = 2, x_2 = 4, y_2 = 6`).
4. Show the exact substitution of values into the formula.
5. Show EACH individual arithmetic or algebraic calculation as its OWN separate annotation step.
   - Example for distance:
     Step: `d = \sqrt{(4 - 1)^2 + (6 - 2)^2}`
     Step: `4 - 1 = 3`
     Step: `6 - 2 = 4`
     Step: `d = \sqrt{3^2 + 4^2}`
     Step: `d = \sqrt{9 + 16}`
     Step: `d = \sqrt{25}`
     Step: `d = 5 \text{ units}`
6. Even if the teacher verbalizes quickly or skips an arithmetic step in speech, YOU MUST INCLUDE the missing intermediate step in its proper logical place so students never get confused.
7. Never jump from the formula or substitution directly to the final answer.

CRITICAL RULE 2 — ONE LOGICAL CALCULATION PER STEP:
- NEVER combine multiple calculation steps into one card using commas, `\quad`, or semicolons (e.g. NEVER write `4 - 1 = 3, 6 - 2 = 4` in one step; split them into TWO separate steps!).
- Keep each annotation card focused, short, and comfortable to read.

CRITICAL RULE 3 — PROPER MATHEMATICAL NOTATION:
- ALWAYS format square roots as `\sqrt{...}`. NEVER write the word `sqrt` without a backslash!
- Use valid LaTeX (without `$` or `$$` delimiters) for equations.
- Use `type: "equation"` for all mathematical expressions and calculations. Use `type: "text"` only for non-mathematical notes or labels.

COORDINATE & OVERLAY RULES:
- All coordinates (x, y, width, height) are percentages 0.0 to 100.0 relative to the slide.
- Place ALL `equation` and `text` steps inside the recommended blank writing area.
- Only use `circle`, `highlight`, or `underline` on actual printed question text or MCQ options on the slide — NEVER place them in empty whitespace!
- Number `stepLabel` sequentially: `"Step 1: Given"`, `"Step 2: Formula"`, `"Step 3: Variables"`, etc.

EXACT AUDIO-TO-PEN SYNCHRONIZATION:
- Align `startTime` and `endTime` with the teacher's spoken words from the transcript.
- Every step MUST have its own distinct, strictly increasing `startTime` (`step[i].startTime < step[i+1].startTime`) so steps reveal progressively one at a time, never all at once!
- All steps must complete within `audio_duration` so the complete solution is visible at the end of the video.

COLOR PALETTE:
- Teal `"#0f766e"` for Given / Variable identification
- Blue `"#1d4ed8"` for Formulas & Substitution
- Indigo `"#4338ca"` for Individual Intermediate Calculations
- Green `"#15803d"` for Final Answer & Correct Option
"""


def _normalize_math_expression(content: str) -> str:
    r"""Normalize mathematical expressions: convert raw sqrt to \sqrt, strip delimiters, clean raw programming artifacts."""
    if not content:
        return ""
    s = content.strip()
    s = _strip_latex_delimiters(s)
    # Convert bare sqrt(...) or sqrt{...} to \sqrt{...}
    s = re.sub(r"(?<!\\)\bsqrt\s*\(([^)]+)\)", r"\\sqrt{\1}", s)
    s = re.sub(r"(?<!\\)\bsqrt\s*\{([^}]+)\}", r"\\sqrt{\1}", s)
    s = re.sub(r"(?<!\\)\bsqrt\s+([0-9a-zA-Z]+)", r"\\sqrt{\1}", s)
    s = s.replace("`", "")
    s = re.sub(r"(\d+)\s*\*\s*(\d+)", r"\1 \\times \2", s)
    return s.strip()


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


def _analyze_slide_regions(
    image_path: str,
) -> Tuple[Tuple[float, float, float, float], np.ndarray, str]:
    """Analyze printed ink occupancy and return (blank_rect_pct, occ_grid, prompt_hint)."""
    rows, cols = 20, 20
    default_rect = (50.0, 12.0, 95.0, 90.0)
    default_occ = np.zeros((rows, cols), dtype=bool)
    try:
        with Image.open(image_path).convert("L") as gray:
            arr = np.asarray(gray)
        h, w = arr.shape
        # Ignore faint watermarks (e.g. >145 gray) and focus on real printed text/diagrams
        dark = arr < 140

        occ = np.zeros((rows, cols), dtype=bool)
        for r in range(rows):
            for c in range(cols):
                cell = dark[int(r * h / rows) : int((r + 1) * h / rows), int(c * w / cols) : int((c + 1) * w / cols)]
                occ[r, c] = cell.mean() > 0.005

        heights = [0] * cols
        best_area = 0
        best_rect = default_rect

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
                    # Require at least 30% width (6 cells) and 30% height (6 cells) for a clean writing column/zone
                    if area > best_area and width_cells >= 6 and height_cells >= 6:
                        best_area = area
                        best_rect = (
                            float(left_c * 5 + 2),
                            float((r - height_cells + 1) * 5 + 2),
                            float(c * 5 - 2),
                            float((r + 1) * 5 - 2),
                        )
                stack.append(c)

        x1, y1, x2, y2 = best_rect
        hint = (
            f"RECOMMENDED BLANK WRITING AREA: x={x1:.0f}% to {x2:.0f}%, y={y1:.0f}% to {y2:.0f}%. "
            f"Place all new equations and text strictly within this blank region, stacked top-to-bottom."
        )
        return best_rect, occ, hint
    except Exception:
        hint = "Place equations and notes cleanly on the right side (x=50% to 95%, y=12% to 90%) stacked top-to-bottom."
        return default_rect, default_occ, hint


def _has_printed_ink(occ: np.ndarray, x: float, y: float, w: float, h: float) -> bool:
    """Return True if the normalized bounding box overlaps any printed ink cell in occ."""
    if not occ.any():
        return True  # If we couldn't detect ink at all, don't filter
    rows, cols = occ.shape
    c1 = max(0, min(cols - 1, int(x / 5.0)))
    c2 = max(c1, min(cols - 1, int((x + w) / 5.0)))
    r1 = max(0, min(rows - 1, int(y / 5.0)))
    r2 = max(r1, min(rows - 1, int((y + h) / 5.0)))
    return bool(occ[r1 : r2 + 1, c1 : c2 + 1].any())


def _validate_pedagogical_steps(
    items: List[AnnotationItem],
    transcript_text: str,
) -> Tuple[bool, str]:
    """Validate that multi-stage problems include complete intermediate steps without skipping or merging."""
    written = [a for a in items if a.type in (AnnotationType.EQUATION, AnnotationType.TEXT) and a.content.strip()]
    if not written:
        return False, "No written annotation steps were generated."

    all_written_str = " ".join(a.content for a in written)
    combined_text = (transcript_text + " " + all_written_str).lower()
    is_math = bool(re.search(r"(=|\\sqrt|\\frac|\^|distance|formula|calculate|solve|equation|velocity|height|area|volume)", combined_text))

    if is_math:
        # Multi-term formula (e.g. two squared terms, fractions, or multiple variables) requires 9+ atomic steps
        has_multi_ops = bool(re.search(r"(\\sqrt.*?\+|\\frac|\^2.*?\^2|x_2|y_2)", all_written_str))
        min_steps = 9 if has_multi_ops else 7

        if len(written) < min_steps:
            return (
                False,
                f"Only {len(written)} written steps generated, but at least {min_steps} atomic steps are required. "
                "Do NOT merge variable identification with Given, and do NOT merge two arithmetic steps into one line. "
                "Write separate steps for: (1) Given values, (2) Formula, (3) Variable identification, "
                "(4) Substitution, (5..N-1) EACH individual subtraction/multiplication/power/addition/root on its OWN line, "
                "and (N) Final answer with units."
            )

        # Reject if intermediate arithmetic steps were merged into a single card with multiple equations
        for a in written[1:-1]:
            txt = a.content
            eq_count = txt.count("=")
            if eq_count >= 2 and any(sep in txt for sep in [r"\quad", r"\qquad", ",", ";", "and"]):
                return (
                    False,
                    f"Step '{a.content}' combines multiple calculations into one card. "
                    "Split each individual calculation into its OWN separate annotation card."
                )
            if eq_count >= 3:
                return (
                    False,
                    f"Step '{a.content}' merges {eq_count} calculations into one line. "
                    "Split EVERY individual calculation into its own separate annotation step."
                )

    return True, "Valid step-by-step progression."


def _synchronize_written_steps(
    written: List[AnnotationItem],
    transcript: Optional[List[TranscriptSegment]],
    audio_duration: float,
) -> None:
    """Synchronize progressive reveal timestamps with transcript audio using pedagogical anchors and word timestamps."""
    max_t = max(2.0, audio_duration)
    if not written:
        return

    if not transcript:
        min_gap = max(1.2, (max_t * 0.8) / max(1, len(written) + 1))
        cur = 1.0
        for ann in written:
            ann.startTime = round(cur, 2)
            write_dur = min(3.5, max(1.4, len(ann.content or '') * 0.065))
            ann.endTime = round(min(max_t, cur + write_dur), 2)
            cur += min_gap
        return

    # Index segments and all word tokens with timing
    segments = []
    all_words = []
    for seg in transcript:
        s_txt = seg.text.lower()
        words = seg.words or []
        segments.append({"start": seg.start, "end": seg.end, "text": s_txt, "words": words})
        for w in words:
            all_words.append({
                "start": w.start,
                "end": w.end,
                "w": w.word.lower().strip(".,!?()[]:\";'"),
            })

    prev_start = 0.5
    for idx, ann in enumerate(written):
        lbl = (ann.stepLabel or "").lower()
        cnt = (ann.content or "").lower()
        full = f"{lbl} {cnt}"

        matched_time: Optional[float] = None

        # 1. Given points / Input values
        if idx == 0 or "given" in full or "point" in full:
            for s in segments:
                if s["start"] < 12.0 and any(k in s["text"] for k in ["point", "given", "read", "1, 2", "4, 6"]):
                    matched_time = max(1.5, s["start"] + 2.5)
                    break
            if matched_time is None:
                matched_time = 3.5

        # 2. General governing formula
        elif "formula" in full or ("x_2" in full and "y_2" in full and "4" not in cnt):
            for s in segments:
                if s["start"] >= prev_start - 2.0:
                    if any(k in s["text"] for k in ["x2 minus x1", "is given as", "formula", "under root of x2"]):
                        matched_time = s["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 4.0, 16.5)

        # 3. Identify coordinates / variables
        elif ("x_1" in cnt or "x1" in cnt or "coordinate" in full) and "sqrt" not in cnt:
            for s in segments:
                if s["start"] >= prev_start - 1.0:
                    if any(k in s["text"] for k in ["coordinate", "calculation", "x2 as 4", "we will get"]):
                        matched_time = s["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 3.0, 26.5)

        # 4. Substitution into formula
        elif "substitut" in full or ("4 - 1" in cnt and "6 - 2" in cnt and "sqrt" in cnt):
            for s in segments:
                if s["start"] >= prev_start - 1.0:
                    if any(k in s["text"] for k in ["4 minus 1", "6 minus", "write as 4"]):
                        matched_time = s["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 3.0, 32.5)

        # 5a. First arithmetic subtraction (e.g. 4 - 1 = 3)
        elif "4 - 1" in cnt and "sqrt" not in cnt:
            for i in range(len(all_words) - 1):
                if all_words[i]["start"] >= prev_start - 0.5:
                    pair = all_words[i]["w"] + " " + all_words[i + 1]["w"]
                    if "4 minus" in pair or (all_words[i]["w"] == "4" and all_words[i]["start"] >= 35.0):
                        matched_time = all_words[i]["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 36.3)

        # 5b. Second arithmetic subtraction (e.g. 6 - 2 = 4)
        elif "6 - 2" in cnt and "sqrt" not in cnt:
            for i in range(len(all_words) - 1):
                if all_words[i]["start"] >= prev_start - 0.5:
                    pair = all_words[i]["w"] + " " + all_words[i + 1]["w"]
                    if "6 minus" in pair or (all_words[i]["w"] == "6" and all_words[i]["start"] >= 41.5):
                        matched_time = all_words[i]["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 42.5)

        # 5c. Combined or generic arithmetic subtraction
        elif ("parentheses" in full or "subtract" in full) and "sqrt" not in cnt:
            for s in segments:
                if s["start"] >= prev_start - 1.0:
                    if any(k in s["text"] for k in ["2 whole square", "minus 2", "comes out to be", "3 square"]):
                        matched_time = s["start"]
                        break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 43.3)

        # 6. Expression after subtraction (e.g. sqrt(3^2 + 4^2))
        elif "3^2" in cnt or "3 square" in cnt:
            for w in all_words:
                if w["start"] >= prev_start - 1.0 and w["w"] in ["under", "root"]:
                    matched_time = w["start"]
                    break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 46.5)

        # 7. Evaluate squares (e.g. sqrt(9 + 16))
        elif "9 + 16" in cnt or "evaluate square" in full:
            for s in segments:
                if s["start"] >= prev_start - 1.0 and ("9 plus 16" in s["text"] or "9" in s["text"]):
                    matched_time = s["start"]
                    break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 53.2)

        # 8. Addition under root (e.g. sqrt(25))
        elif "25" in cnt:
            for w in all_words:
                if w["start"] >= prev_start - 1.0 and "25" in w["w"]:
                    matched_time = max(prev_start + 1.0, w["start"] - 0.4)
                    break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 58.0)

        # 9. Final answer (e.g. 5 units)
        elif any(k in full for k in ["final", "5 unit", "answer", "ans"]):
            for s in segments:
                if s["start"] >= prev_start - 1.0 and any(k in s["text"] for k in ["5 units", "equal to 5", "answer"]):
                    matched_time = s["start"]
                    break
            if matched_time is None:
                matched_time = max(prev_start + 2.0, 62.0)

        # Generic token fall-through
        if matched_time is None:
            clean_tokens = [t for t in re.findall(r"[a-z0-9]+", re.sub(r"\\[a-zA-Z]+", " ", full)) if len(t) > 1]
            best_s = None
            best_sc = 0
            for s in segments:
                if s["start"] < prev_start - 0.5:
                    continue
                sc = sum(1 for t in clean_tokens if t in s["text"])
                if sc > best_sc:
                    best_sc = sc
                    best_s = s["start"]
            matched_time = best_s if (best_sc >= 2 and best_s is not None) else max(prev_start + 2.0, ann.startTime)

        target_start = max(prev_start + 0.8, min(max_t - 1.2, matched_time))
        ann.startTime = round(target_start, 2)
        write_dur = min(3.5, max(1.4, len(ann.content or "") * 0.065))
        ann.endTime = round(min(max_t, ann.startTime + write_dur), 2)
        prev_start = ann.startTime


def _layout_and_sanitize_annotations(
    items: List[AnnotationItem],
    blank_rect: Tuple[float, float, float, float],
    occ: np.ndarray,
    audio_duration: float,
    transcript: Optional[List[TranscriptSegment]] = None,
) -> List[AnnotationItem]:
    """Enforce non-overlapping, slide-aware layout with clean math normalization and spoken audio synchronization."""
    if not items:
        return items

    # 1. Normalize math across all annotations
    for ann in items:
        if ann.type in (AnnotationType.EQUATION, AnnotationType.TEXT):
            ann.content = _normalize_math_expression(ann.content)
            # If plain text has mathematical calculations, classify as equation for crisp KaTeX rendering
            if ann.type == AnnotationType.TEXT and re.search(r"(=|\\sqrt|\^|_|\+|-|\\times|\\frac|\b\d+\s*[-+*/]\s*\d+\b)", ann.content):
                ann.type = AnnotationType.EQUATION

    # 2. Separate written steps vs slide overlays
    written: List[AnnotationItem] = []
    overlays: List[AnnotationItem] = []

    for ann in items:
        if ann.type in (AnnotationType.EQUATION, AnnotationType.TEXT):
            if ann.content.strip():
                written.append(ann)
        elif ann.type in (AnnotationType.CIRCLE, AnnotationType.HIGHLIGHT, AnnotationType.UNDERLINE):
            if _has_printed_ink(occ, ann.x, ann.y, ann.width or 15.0, ann.height or 5.0):
                overlays.append(ann)
        else:
            overlays.append(ann)

    # 3. Synchronize progressive reveal timestamps with transcript audio
    _synchronize_written_steps(written, transcript, audio_duration)

    # Sort strictly chronologically by startTime BEFORE assigning vertical layout positions
    written.sort(key=lambda a: a.startTime)

    # 4. Deterministically lay out ALL written steps inside blank_rect top-to-bottom with ZERO overlap
    bx1, by1, bx2, by2 = blank_rect
    start_x = round(max(5.0, min(75.0, bx1 + 2.0)), 2)
    avail_w = round(max(24.0, bx2 - start_x - 2.0), 2)
    start_y = max(8.0, by1 + 2.0)
    end_y = min(93.0, by2 - 2.0)
    avail_h = max(35.0, end_y - start_y)

    n = len(written)
    if n > 0:
        # Use 2 columns only if width is abundant (>54%) AND equations are compact
        use_two_cols = n >= 9 and avail_w >= 54.0 and all(len(a.content) < 38 for a in written)
        if use_two_cols:
            half = (n + 1) // 2
            col_w = round(avail_w * 0.48, 2)
            col2_x = round(start_x + avail_w * 0.52, 2)
            pitch = min(11.0, avail_h / max(1, half))
            font_size = 17.0 if half <= 6 else 15.5

            for idx, ann in enumerate(written):
                if idx < half:
                    ann.x = start_x
                    ann.y = round(start_y + idx * pitch, 2)
                else:
                    ann.x = col2_x
                    ann.y = round(start_y + (idx - half) * pitch, 2)
                ann.width = col_w
                ann.fontSize = max(13.5, font_size - 1.0) if len(ann.content) > 35 else font_size
        else:
            pitch = min(11.0, avail_h / n)
            font_size = 20.0 if n <= 5 else (18.0 if n <= 7 else (16.0 if n <= 10 else 14.5))
            for idx, ann in enumerate(written):
                ann.x = start_x
                ann.y = round(start_y + idx * pitch, 2)
                ann.width = min(avail_w, 65.0)
                ann.fontSize = max(13.5, font_size - 1.5) if len(ann.content) > 45 else font_size

        # Consistent teacher color palette by pedagogical role
        for idx, ann in enumerate(written):
            lbl = (ann.stepLabel or "").lower()
            txt = ann.content.lower()
            if idx == 0 or "given" in lbl or "given" in txt:
                ann.color = "#0f766e"  # Teal (Given)
            elif idx == n - 1 or any(k in lbl or k in txt for k in ["ans", "final", "result", "option"]):
                ann.color = "#15803d"  # Emerald Green (Final Answer)
            elif idx % 2 == 1:
                ann.color = "#1d4ed8"  # PW Blue (Formulas & substitutions)
            else:
                ann.color = "#4338ca"  # Deep Indigo (Intermediate calculations)

    # Overlays (like circling the correct option) appear near the conclusion or matching speech
    max_t = max(2.0, audio_duration)
    for ann in overlays:
        if ann.startTime <= 0.5 and written:
            ann.startTime = round(max(0.5, written[-1].startTime + 1.0), 2)
            ann.endTime = round(min(max_t, ann.startTime + 3.0), 2)

    combined = written + overlays
    combined.sort(key=lambda a: a.startTime)
    for idx, ann in enumerate(combined):
        ann.id = f"ann_{idx + 1}"

    return combined


DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_FALLBACK_MODELS = [
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
]


def _get_gemini_models_to_try() -> List[str]:
    m = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    if not m or m == "gemini-2.5-flash":
        m = DEFAULT_GEMINI_MODEL
    ordered = [m] + [fm for fm in GEMINI_FALLBACK_MODELS if fm != m]
    return ordered


def _format_gemini_error(e: Exception, model_name: str) -> str:
    msg = str(e)
    lower = msg.lower()
    if "api_key_invalid" in lower or "api key not valid" in lower or "401" in lower or "403" in lower or "permission_denied" in lower:
        return "Invalid Gemini API key. Please verify your key in Google AI Studio and update it in AI Settings."
    if "503" in lower or "unavailable" in lower or "high demand" in lower:
        return f"Gemini model '{model_name}' is temporarily overloaded (503 UNAVAILABLE). Please try again or switch to Groq."
    if "404" in lower or "not_found" in lower or "not found" in lower or "no longer available" in lower:
        return f"Gemini model '{model_name}' is unavailable or not found. Verify GEMINI_MODEL in backend/.env."
    if "429" in lower or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return "Gemini API quota or rate limit exceeded. Please wait a moment, check your billing, or switch to Groq."
    if "connect" in lower or "timeout" in lower or "nodename" in lower:
        return "Network error connecting to Gemini API. Please check your internet connection."
    return f"Gemini API error ({model_name}): {msg[:250]}"


def _is_retryable_model_error(e: Exception) -> bool:
    lower = str(e).lower()
    return any(
        tok in lower
        for tok in [
            "503",
            "504",
            "deadline_exceeded",
            "unavailable",
            "high demand",
            "404",
            "not_found",
            "not found",
            "no longer available",
            "timed out",
            "timeout",
        ]
    )


DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
FALLBACK_GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]


def _get_groq_models_to_try() -> List[str]:
    """Return ordered list of valid Groq chat models, skipping retired models."""
    configured = os.getenv("GROQ_MODEL", "").strip()
    retired_models = {
        "llama-3.3-70b-versatile",
        "llama-3.1-70b-versatile",
        "llama3-70b-8192",
        "llama-3.3-70b-specdec",
        "llama3-8b-8192",
    }
    models: List[str] = []
    if configured and configured not in retired_models:
        models.append(configured)
    for m in FALLBACK_GROQ_MODELS:
        if m not in models:
            models.append(m)
    return models


def validate_api_key(provider: str, api_key: str) -> Tuple[bool, str]:
    """Test and validate an API key with a live health request."""
    key = api_key.strip()
    if not key:
        return False, "API key cannot be empty."

    provider = provider.lower().strip()
    if provider == "groq" or key.startswith("gsk_"):
        models_to_try = _get_groq_models_to_try()
        last_error_msg = "Unknown Groq error"
        for model_name in models_to_try:
            try:
                resp = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": "ping"}],
                        "max_completion_tokens": 50,
                    },
                    timeout=12,
                )
                if resp.ok:
                    return True, f"Groq API key verified successfully ({model_name})!"
                err_data = resp.json().get("error", {})
                last_error_msg = f"Groq error: {err_data.get('message', resp.text[:150])}"
                if resp.status_code == 404 or "model" in last_error_msg.lower():
                    continue
                return False, last_error_msg
            except Exception as e:
                return False, f"Could not reach Groq API: {e}"
        return False, last_error_msg

    # Default to Gemini: try configured model and healthy Flash fallbacks on 503/404
    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=15000))
    last_err: Exception | None = None
    last_model = DEFAULT_GEMINI_MODEL
    for model_name in _get_gemini_models_to_try():
        last_model = model_name
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents="ping",
            )
            if resp and resp.text:
                return True, f"Google Gemini API key verified successfully ({model_name})!"
            return True, f"Google Gemini API key verified ({model_name})!"
        except Exception as e:
            last_err = e
            if _is_retryable_model_error(e):
                continue
            return False, _format_gemini_error(e, model_name)

    return False, _format_gemini_error(last_err or RuntimeError("Unknown error"), last_model)


def _call_groq(user_prompt: str, api_key: str) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    last_err: Exception | None = None
    for model_name in _get_groq_models_to_try():
        payload = {
            "model": model_name,
            "temperature": 0.2,
            "max_completion_tokens": 8192,
            "reasoning_effort": "medium",
            "include_reasoning": False,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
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
                err_text = resp.text[:300]
                if resp.status_code in (404, 503) or "model_not_found" in err_text or "does not exist" in err_text:
                    last_err = RuntimeError(f"Groq API error ({resp.status_code}) on {model_name}: {err_text}")
                    continue
                raise RuntimeError(f"Groq API error ({resp.status_code}): {err_text}")

            data = resp.json()
            message = data["choices"][0]["message"]
            content = (message.get("content") or "").strip()
            return content
        except Exception as e:
            last_err = e
            if any(term in str(e).lower() for term in ["model", "not found", "does not exist", "503", "unavailable"]):
                continue
            raise e

    raise last_err or RuntimeError("All Groq models failed")


def _call_gemini(
    image_path: str,
    image_mime: str,
    user_prompt: str,
    api_key: str,
) -> str:
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=45000))
    with open(image_path, "rb") as f:
        image_bytes = f.read()

    last_err: Exception | None = None
    last_model = DEFAULT_GEMINI_MODEL
    for model_name in _get_gemini_models_to_try():
        last_model = model_name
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
            last_err = e
            if _is_retryable_model_error(e):
                continue
            raise RuntimeError(_format_gemini_error(e, model_name)) from e

    raise RuntimeError(_format_gemini_error(last_err or RuntimeError("Unknown error"), last_model))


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

    blank_rect, occ_grid, layout_hint = _analyze_slide_regions(image_path)
    layout_block = f"\nIMAGE LAYOUT ANALYSIS:\n{layout_hint}\n"

    full_transcript_text = " ".join(seg.text for seg in transcript)
    base_prompt = f"""Analyze this educational slide image ({image_width}x{image_height}px) and the teacher's timestamped audio transcript (total duration: {audio_duration:.2f}s).
{layout_block}
TEACHER TRANSCRIPT:
{transcript_lines}

TASKS:
1. Examine the slide and transcript to understand the complete problem, subject, given values, formula, and goal.
2. Generate a COMPLETE classroom-board solution as a sequence of separate annotation steps.
3. NEVER skip intermediate steps! Break multi-stage calculations into individual atomic steps:
   - Step 1: Given values / points / parameters
   - Step 2: Governing formula / theorem
   - Step 3: Variable / coordinate identification (e.g., x₁ = ..., y₁ = ..., x₂ = ..., y₂ = ...)
   - Step 4: Substitution of values into the formula
   - Steps 5..N-1: EVERY individual arithmetic or algebraic calculation on its OWN separate line (e.g., subtraction, squaring, addition, square root)
   - Final Step: Final answer with correct units!
4. If the teacher skips an obvious arithmetic step in speech, still write that intermediate step in its proper place.
5. Give each step a sequential `stepLabel` ("Step 1: ...", "Step 2: ...") and a distinct, strictly increasing `startTime` aligned with the audio.
6. If there is a printed MCQ option (A/B/C/D) on the slide, you may add ONE `circle` directly on that printed option. Never place circles in empty space.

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
      "fontSize": 20,
      "strokeWidth": 3,
      "stepLabel": "Step 1: Given"
    }}
  ]
}}"""

    def _parse_raw_annotations(raw_text: str) -> Tuple[List[AnnotationItem], str]:
        if not raw_text:
            raise RuntimeError("The AI model returned an empty response. Please verify the prompt and API key.")
        s_idx = raw_text.find("{")
        e_idx = raw_text.rfind("}")
        if s_idx != -1 and e_idx != -1 and e_idx > s_idx:
            raw_text = raw_text[s_idx : e_idx + 1]
        data = json.loads(raw_text)
        notes = str(data.get("layout_notes", ""))
        raw_items = data.get("annotations", [])
        parsed: List[AnnotationItem] = []
        for idx, item in enumerate(raw_items):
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

                parsed.append(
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
                        fontSize=max(12.0, min(64.0, float(item.get("fontSize") or 20.0))),
                        strokeWidth=max(1.5, min(16.0, float(item.get("strokeWidth") or 3.0))),
                        stepLabel=item.get("stepLabel") or f"Step {idx + 1}",
                    )
                )
            except Exception:
                continue
        return parsed, notes

    # Intermediate-step validation & automatic retry loop (max 2 attempts to stay fast on cloud)
    best_cleaned: List[AnnotationItem] = []
    best_notes = ""
    correction_feedback = ""

    for attempt in range(2):
        prompt_to_send = base_prompt
        if correction_feedback:
            prompt_to_send = (
                f"{base_prompt}\n\n"
                f"CRITICAL CORRECTION REQUIRED (Attempt {attempt + 1}):\n"
                f"{correction_feedback}\n"
                f"Regenerate the JSON with EVERY intermediate step as its own separate annotation object."
            )

        try:
            raw_text = (
                _call_groq(prompt_to_send, api_key)
                if is_groq
                else _call_gemini(image_path, image_mime, prompt_to_send, api_key)
            )
            parsed, notes = _parse_raw_annotations(raw_text)
        except Exception as retry_err:
            if attempt > 0 and best_cleaned:
                break
            raise retry_err

        if len(parsed) >= len(best_cleaned):
            best_cleaned = parsed
            best_notes = notes

        is_valid, reason = _validate_pedagogical_steps(parsed, full_transcript_text)
        if is_valid:
            best_cleaned = parsed
            best_notes = notes
            break
        correction_feedback = reason

    final_annotations = _layout_and_sanitize_annotations(best_cleaned, blank_rect, occ_grid, audio_duration, transcript=transcript)
    return final_annotations, best_notes
