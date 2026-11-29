import io
import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

import av
from PIL import Image
from playwright.async_api import async_playwright

from models import AnnotationItem

STATIC_KATEX_DIR = Path(__file__).resolve().parent.parent / "static_katex"


def _find_ffmpeg() -> Optional[str]:
    """Find system ffmpeg executable if available."""
    candidates = [
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/usr/bin/ffmpeg",
    ]
    for c in candidates:
        if c and os.path.exists(c) and os.access(c, os.X_OK):
            return c
    return None


def _compute_canvas_size(image_width: int, image_height: int, max_dim: int = 1280) -> tuple[int, int]:
    """Scale image dimensions to <= max_dim while preserving aspect ratio and ensuring even dimensions for H.264."""
    scale = min(1.0, max_dim / max(image_width, image_height))
    if max(image_width, image_height) < 720:
        scale = 960 / max(image_width, image_height)
    w = int(round(image_width * scale))
    h = int(round(image_height * scale))
    # H.264 requires even width and height
    w = w if w % 2 == 0 else w + 1
    h = h if h % 2 == 0 else h + 1
    return max(2, w), max(2, h)


def _build_render_html(
    image_uri: str,
    width: int,
    height: int,
    annotations: List[AnnotationItem],
    katex_css_uri: str,
    katex_js_uri: str,
) -> str:
    annotations_json = json.dumps([a.model_dump() for a in annotations])
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<link rel="stylesheet" href="{katex_css_uri}" />
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Caveat:wght@600;700&family=Kalam:wght@700&family=Plus+Jakarta+Sans:wght@600;700&display=swap" rel="stylesheet">
<script src="{katex_js_uri}"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: #ffffff;
    font-family: 'Kalam', 'Caveat', 'Chalkboard SE', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  }}
  #stage {{
    position: relative;
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: #ffffff;
  }}
  #bg-image {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: fill;
    user-select: none;
  }}
  #svg-layer {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }}
  #html-layer {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }}
  .ann-box {{
    position: absolute;
    transform-origin: left top;
    line-height: 1.45;
    white-space: nowrap;
    padding: 4px 11px;
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.94);
    border: 1px solid rgba(226, 232, 240, 0.9);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
    display: inline-flex;
    align-items: center;
  }}
  .ann-text {{
    font-family: 'Kalam', 'Caveat', 'Chalkboard SE', -apple-system, sans-serif;
    font-weight: 700;
    letter-spacing: 0.2px;
  }}
  .ann-equation {{
    font-family: 'Plus Jakarta Sans', -apple-system, sans-serif;
    font-weight: 600;
  }}
  .ann-equation .katex {{
    font-size: 1.05em;
  }}
  .pen-stylus {{
    position: absolute;
    width: 28px;
    height: 28px;
    transform: translate(-3px, -24px);
    pointer-events: none;
    z-index: 50;
    filter: drop-shadow(0 2px 3px rgba(0,0,0,0.28));
  }}
</style>
</head>
<body>
  <div id="stage">
    <img id="bg-image" src="{image_uri}" />
    <svg id="svg-layer" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg"></svg>
    <div id="html-layer"></div>
  </div>

<script>
const W = {width};
const H = {height};
const ANNOTATIONS = {annotations_json};

const svgLayer = document.getElementById('svg-layer');
const htmlLayer = document.getElementById('html-layer');

function clamp01(v) {{ return Math.max(0, Math.min(1, v)); }}

function easeOutCubic(t) {{
  return 1 - Math.pow(1 - t, 3);
}}

function renderCleanMathOrText(el, ann) {{
  let raw = (ann.content || '').trim();
  let s = raw.replace(/`/g, '');
  // Normalize unslashed sqrt: convert bare sqrt(...) or sqrt{{...}} to \\sqrt{{...}} without duplicating backslashes
  s = s.replace(/\\\\+sqrt/g, '\\\\sqrt');
  s = s.replace(/(^|[^\\\\])sqrt\\s*([\\(\\{{])/g, '$1\\\\sqrt$2');
  s = s.replace(/(^|[^\\\\])sqrt\\s+([0-9a-zA-Z]+)/g, '$1\\\\sqrt{{$2}}');
  s = s.replace(/\\\\+sqrt/g, '\\\\sqrt');
  s = s.replace(/(\\d+)\\s*\\*\\s*(\\d+)/g, '$1 \\\\times $2');

  const hasMath = ann.type === 'equation' || /[=\\\\^_{{}}]|\\\\b(sqrt|frac|times|pm)\\\\b/i.test(s);

  if (hasMath && window.katex) {{
    try {{
      window.katex.render(s, el, {{
        throwOnError: false,
        displayMode: false,
      }});
      if (!el.querySelector('.katex-error')) {{
        return;
      }}
    }} catch (e) {{}}
  }}

  // High-legibility Unicode fallback (guarantees real √ symbol and strips raw LaTeX tags)
  let clean = s;
  clean = clean.replace(/\\\\sqrt\\{{([^}}]+)\\}}/g, '√($1)');
  clean = clean.replace(/\\\\sqrt\\(([^)]+)\\)/g, '√($1)');
  clean = clean.replace(/\\\\bsqrt\\{{([^}}]+)\\}}/g, '√($1)');
  clean = clean.replace(/\\\\bsqrt\\(([^)]+)\\)/g, '√($1)');
  clean = clean.replace(/\\\\bsqrt\\s+([0-9a-zA-Z]+)/g, '√$1');
  clean = clean.replace(/\\\\times/g, '×');
  clean = clean.replace(/\\\\cdot/g, '·');
  clean = clean.replace(/\\\\pm/g, '±');
  clean = clean.replace(/\\\\approx/g, '≈');
  clean = clean.replace(/\\\\neq/g, '≠');
  clean = clean.replace(/\\\\le\\\\b/g, '≤');
  clean = clean.replace(/\\\\ge\\\\b/g, '≥');
  clean = clean.replace(/\\\\pi\\\\b/g, 'π');
  clean = clean.replace(/\\\\theta\\\\b/g, 'θ');
  clean = clean.replace(/\\\\quad/g, '  ');
  clean = clean.replace(/\\\\qquad/g, '    ');
  clean = clean.replace(/\\\\[,;!]/g, ' ');
  clean = clean.replace(/\\\\text\\{{([^}}]+)\\}}/g, '$1');
  clean = clean.replace(/\\\\mathrm\\{{([^}}]+)\\}}/g, '$1');
  clean = clean.replace(/\\\\mathbf\\{{([^}}]+)\\}}/g, '$1');
  clean = clean.replace(/\\^2\\\\b/g, '²');
  clean = clean.replace(/\\^3\\\\b/g, '³');
  clean = clean.replace(/\\^0\\\\b/g, '⁰');
  clean = clean.replace(/\\^1\\\\b/g, '¹');
  clean = clean.replace(/_1\\\\b/g, '₁');
  clean = clean.replace(/_2\\\\b/g, '₂');
  clean = clean.replace(/_0\\\\b/g, '₀');
  clean = clean.replace(/_x\\\\b/g, 'ₓ');
  clean = clean.replace(/_y\\\\b/g, 'ᵧ');
  clean = clean.replace(/[\\{{}}]/g, '');
  clean = clean.replace(/\\\\/g, '');
  el.textContent = clean;
}}

// Pre-build DOM & SVG elements once for fast frame updates
const rendered = ANNOTATIONS.map((ann) => {{
  const px = (ann.x / 100) * W;
  const py = (ann.y / 100) * H;
  const pw = ((ann.width ?? 25) / 100) * W;
  const ph = ((ann.height ?? 6) / 100) * H;
  const px2 = ann.x2 != null ? (ann.x2 / 100) * W : px + pw;
  const py2 = ann.y2 != null ? (ann.y2 / 100) * H : py;

  if (ann.type === 'equation' || ann.type === 'text') {{
    const el = document.createElement('div');
    el.className = 'ann-box ' + (ann.type === 'equation' ? 'ann-equation' : 'ann-text');
    el.style.left = px + 'px';
    el.style.top = py + 'px';
    el.style.color = ann.color || '#1d4ed8';
    const scaledFont = Math.max(13.5, (ann.fontSize || 20) * (W / 1000));
    el.style.fontSize = scaledFont + 'px';
    el.style.opacity = '0';

    renderCleanMathOrText(el, ann);
    htmlLayer.appendChild(el);

    const pen = document.createElement('div');
    pen.className = 'pen-stylus';
    pen.style.color = ann.color || '#1d4ed8';
    pen.innerHTML = `<svg viewBox="0 0 24 24" width="28" height="28" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M3 21L4.5 15.5L16.5 3.5C17.3 2.7 18.7 2.7 19.5 3.5L20.5 4.5C21.3 5.3 21.3 6.7 20.5 7.5L8.5 19.5L3 21Z" fill="#ffffff" stroke="${{ann.color || '#1d4ed8'}}" stroke-width="2" stroke-linejoin="round"/>
      <path d="M14.5 5.5L18.5 9.5" stroke="${{ann.color || '#1d4ed8'}}" stroke-width="2"/>
      <circle cx="3" cy="21" r="1.8" fill="${{ann.color || '#1d4ed8'}}"/>
    </svg>`;
    pen.style.display = 'none';
    htmlLayer.appendChild(pen);

    return {{ ann, kind: 'html', el, pen, px, py }};
  }}

  if (ann.type === 'highlight') {{
    const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    rect.setAttribute('x', px);
    rect.setAttribute('y', py);
    rect.setAttribute('width', pw);
    rect.setAttribute('height', ph);
    rect.setAttribute('rx', 4);
    rect.setAttribute('fill', ann.color || '#facc15');
    rect.setAttribute('fill-opacity', '0.38');
    rect.style.opacity = '0';
    svgLayer.appendChild(rect);
    return {{ ann, kind: 'highlight', rect, pw }};
  }}

  if (ann.type === 'underline') {{
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const yMid = py + ph * 0.5;
    const xEnd = ann.x2 != null ? px2 : px + pw;
    const midX = (px + xEnd) / 2;
    const d = `M ${{px}} ${{py}} Q ${{midX}} ${{py + 3}} ${{xEnd}} ${{ann.y2 != null ? py2 : py}}`;
    path.setAttribute('d', d);
    path.setAttribute('stroke', ann.color || '#dc2626');
    path.setAttribute('stroke-width', ann.strokeWidth || 3);
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('fill', 'none');
    svgLayer.appendChild(path);
    const len = path.getTotalLength() || 100;
    path.style.strokeDasharray = len;
    path.style.strokeDashoffset = len;
    return {{ ann, kind: 'stroke', path, len }};
  }}

  if (ann.type === 'circle') {{
    const ellipse = document.createElementNS('http://www.w3.org/2000/svg', 'ellipse');
    const cx = px + pw / 2;
    const cy = py + ph / 2;
    ellipse.setAttribute('cx', cx);
    ellipse.setAttribute('cy', cy);
    ellipse.setAttribute('rx', Math.max(8, pw / 2));
    ellipse.setAttribute('ry', Math.max(8, ph / 2));
    ellipse.setAttribute('stroke', ann.color || '#dc2626');
    ellipse.setAttribute('stroke-width', ann.strokeWidth || 3);
    ellipse.setAttribute('stroke-linecap', 'round');
    ellipse.setAttribute('fill', 'none');
    svgLayer.appendChild(ellipse);
    const len = ellipse.getTotalLength() || 150;
    ellipse.style.strokeDasharray = len;
    ellipse.style.strokeDashoffset = len;
    return {{ ann, kind: 'stroke', path: ellipse, len }};
  }}

  if (ann.type === 'arrow') {{
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', px);
    line.setAttribute('y1', py);
    line.setAttribute('x2', px2);
    line.setAttribute('y2', py2);
    line.setAttribute('stroke', ann.color || '#dc2626');
    line.setAttribute('stroke-width', ann.strokeWidth || 3);
    line.setAttribute('stroke-linecap', 'round');

    const angle = Math.atan2(py2 - py, px2 - px);
    const headLen = 12;
    const hx1 = px2 - headLen * Math.cos(angle - Math.PI / 6);
    const hy1 = py2 - headLen * Math.sin(angle - Math.PI / 6);
    const hx2 = px2 - headLen * Math.cos(angle + Math.PI / 6);
    const hy2 = py2 - headLen * Math.sin(angle + Math.PI / 6);
    const head = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
    head.setAttribute('points', `${{hx1}},${{hy1}} ${{px2}},${{py2}} ${{hx2}},${{hy2}}`);
    head.setAttribute('stroke', ann.color || '#dc2626');
    head.setAttribute('stroke-width', ann.strokeWidth || 3);
    head.setAttribute('stroke-linecap', 'round');
    head.setAttribute('stroke-linejoin', 'round');
    head.setAttribute('fill', 'none');

    g.appendChild(line);
    g.appendChild(head);
    svgLayer.appendChild(g);

    const len = line.getTotalLength() || 100;
    line.style.strokeDasharray = len;
    line.style.strokeDashoffset = len;
    head.style.opacity = '0';
    return {{ ann, kind: 'arrow', line, head, len }};
  }}

  if (ann.type === 'diagram') {{
    const nested = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    nested.setAttribute('x', px);
    nested.setAttribute('y', py);
    nested.setAttribute('width', pw);
    nested.setAttribute('height', ph);
    nested.setAttribute('viewBox', '0 0 100 100');
    nested.style.color = ann.color || '#7c3aed';
    nested.innerHTML = ann.content || '';
    svgLayer.appendChild(nested);

    const shapes = Array.from(nested.querySelectorAll('path, line, circle, rect, polygon, polyline'));
    const shapeMeta = shapes.map((s) => {{
      let l = 100;
      try {{ l = s.getTotalLength() || 100; }} catch (e) {{}}
      s.style.strokeDasharray = l;
      s.style.strokeDashoffset = l;
      return {{ s, l }};
    }});
    const texts = Array.from(nested.querySelectorAll('text'));
    texts.forEach((t) => {{ t.style.opacity = '0'; }});
    return {{ ann, kind: 'diagram', nested, shapeMeta, texts }};
  }}

  return null;
}}).filter(Boolean);

window.setTime = function(t) {{
  for (const item of rendered) {{
    const {{ ann }} = item;
    const dur = Math.max(0.15, ann.endTime - ann.startTime);
    const rawP = clamp01((t - ann.startTime) / dur);
    const p = rawP;

    if (item.kind === 'html') {{
      if (p <= 0) {{
        item.el.style.opacity = '0';
        item.pen.style.display = 'none';
      }} else {{
        item.el.style.opacity = '1';
        const rightClip = (1 - p) * 100;
        item.el.style.clipPath = `inset(-35% ${{rightClip}}% -35% 0%)`;
        if (p < 0.99) {{
          const rect = item.el.getBoundingClientRect();
          item.pen.style.display = 'block';
          item.pen.style.left = (item.px + rect.width * p) + 'px';
          item.pen.style.top = (item.py + rect.height * 0.5) + 'px';
        }} else {{
          item.pen.style.display = 'none';
        }}
      }}
    }} else if (item.kind === 'highlight') {{
      if (p <= 0) {{
        item.rect.style.opacity = '0';
      }} else {{
        item.rect.style.opacity = '1';
        item.rect.setAttribute('width', item.pw * p);
      }}
    }} else if (item.kind === 'stroke') {{
      item.path.style.strokeDashoffset = item.len * (1 - p);
    }} else if (item.kind === 'arrow') {{
      item.line.style.strokeDashoffset = item.len * (1 - p);
      item.head.style.opacity = p > 0.85 ? String((p - 0.85) / 0.15) : '0';
    }} else if (item.kind === 'diagram') {{
      if (p <= 0) {{
        item.nested.style.opacity = '0';
      }} else {{
        item.nested.style.opacity = '1';
        const n = item.shapeMeta.length || 1;
        item.shapeMeta.forEach((m, idx) => {{
          const localP = clamp01((p * n) - idx);
          m.s.style.strokeDashoffset = m.l * (1 - localP);
        }});
        item.texts.forEach((txt) => {{
          txt.style.opacity = p > 0.7 ? String((p - 0.7) / 0.3) : '0';
        }});
      }}
    }}
  }}
}};
</script>
</body>
</html>"""


async def render_video(
    image_path: str,
    audio_path: str,
    output_path: str,
    annotations: List[AnnotationItem],
    duration: float = 0.0,
    fps: int = 20,
) -> int:
    """Render animated annotations over the question image and mux with original audio via FFmpeg or PyAV."""
    if duration <= 0.0:
        from services.transcriber import get_audio_duration
        duration = get_audio_duration(audio_path)
        if duration <= 0.0:
            duration = max([a.endTime for a in annotations] or [10.0]) + 1.0
    with Image.open(image_path) as img:
        orig_w, orig_h = img.size

    width, height = _compute_canvas_size(orig_w, orig_h, max_dim=1280)
    total_frames = max(1, int(math.ceil(duration * fps)))

    image_uri = Path(image_path).resolve().as_uri()
    katex_css_uri = (STATIC_KATEX_DIR / "katex.min.css").resolve().as_uri()
    katex_js_uri = (STATIC_KATEX_DIR / "katex.min.js").resolve().as_uri()

    html_content = _build_render_html(
        image_uri=image_uri,
        width=width,
        height=height,
        annotations=annotations,
        katex_css_uri=katex_css_uri,
        katex_js_uri=katex_js_uri,
    )

    html_path = Path(output_path).parent / "_render_stage.html"
    html_path.write_text(html_content, encoding="utf-8")

    ffmpeg_bin = _find_ffmpeg()

    async with async_playwright() as p:
        launch_kwargs = {"headless": True}
        if os.path.exists("/Applications/Google Chrome.app"):
            launch_kwargs["channel"] = "chrome"
        try:
            browser = await p.chromium.launch(**launch_kwargs)
        except Exception:
            if "channel" in launch_kwargs:
                launch_kwargs.pop("channel")
            browser = await p.chromium.launch(**launch_kwargs)

        try:
            page = await browser.new_page(viewport={"width": width, "height": height})
            await page.goto(html_path.resolve().as_uri(), wait_until="load")
            try:
                await page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            except Exception:
                pass

            if ffmpeg_bin:
                ffmpeg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "-r",
                    str(fps),
                    "-i",
                    "-",
                    "-i",
                    audio_path,
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-preset",
                    "fast",
                    "-crf",
                    "20",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    output_path,
                ]

                proc = subprocess.Popen(
                    ffmpeg_cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )

                try:
                    for frame_idx in range(total_frames):
                        t = frame_idx / fps
                        await page.evaluate("(t) => window.setTime(t)", t)
                        frame_bytes = await page.screenshot(type="jpeg", quality=90)
                        if proc.stdin:
                            proc.stdin.write(frame_bytes)
                finally:
                    if proc.stdin and not proc.stdin.closed:
                        proc.stdin.close()
                    proc.wait(timeout=120)
                    if proc.returncode != 0:
                        stderr_bytes = proc.stderr.read() if proc.stderr else b""
                        raise RuntimeError(f"FFmpeg failed: {stderr_bytes.decode('utf-8', errors='replace')}")
            else:
                # Built-in PyAV video encoding and audio muxing (requires no external ffmpeg binary)
                container = av.open(output_path, mode="w", format="mp4")
                vstream = container.add_stream("libx264", rate=fps)
                vstream.width = width
                vstream.height = height
                vstream.pix_fmt = "yuv420p"
                vstream.options = {"crf": "20", "preset": "fast"}

                try:
                    in_audio = av.open(audio_path)
                    if in_audio.streams.audio:
                        in_astream = in_audio.streams.audio[0]
                        astream = container.add_stream("aac", rate=in_astream.rate or 44100)
                        for aframe in in_audio.decode(audio=0):
                            for pkt in astream.encode(aframe):
                                container.mux(pkt)
                        for pkt in astream.encode():
                            container.mux(pkt)
                    in_audio.close()
                except Exception as ae:
                    print(f"Warning: Audio muxing notice: {ae}")

                for frame_idx in range(total_frames):
                    t = frame_idx / fps
                    await page.evaluate("(t) => window.setTime(t)", t)
                    frame_bytes = await page.screenshot(type="jpeg", quality=90)
                    img = Image.open(io.BytesIO(frame_bytes))
                    vframe = av.VideoFrame.from_image(img)
                    vframe.pts = frame_idx
                    for pkt in vstream.encode(vframe):
                        container.mux(pkt)

                for pkt in vstream.encode():
                    container.mux(pkt)
                container.close()
        finally:
            await browser.close()

    return os.path.getsize(output_path)
