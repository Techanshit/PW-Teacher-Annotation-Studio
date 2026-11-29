import React, { useMemo, useRef, useState } from 'react';
import katex from 'katex';
import { AnnotationItem } from '../types';

interface AnnotationCanvasProps {
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  annotations: AnnotationItem[];
  currentTime: number;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onMoveAnnotation: (id: string, newX: number, newY: number) => void;
  theme?: 'whiteboard' | 'chalkboard';
}

function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

const EquationHtml: React.FC<{ latex: string }> = ({ latex }) => {
  const html = useMemo(() => {
    let s = (latex || '').trim();
    s = s.replace(/\bsqrt\s*\(([^)]+)\)/g, '\\sqrt{$1}');
    s = s.replace(/\bsqrt\s*\{([^}]+)\}/g, '\\sqrt{$1}');
    s = s.replace(/\bsqrt\s+([0-9a-zA-Z]+)/g, '\\sqrt{$1}');
    s = s.replace(/`/g, '');
    s = s.replace(/(\d+)\s*\*\s*(\d+)/g, '$1 \\times $2');

    try {
      return katex.renderToString(s, {
        throwOnError: false,
        displayMode: false,
      });
    } catch {
      let clean = s;
      clean = clean.replace(/\\sqrt\{([^}]+)\}/g, '√($1)');
      clean = clean.replace(/\bsqrt\{([^}]+)\}/g, '√($1)');
      clean = clean.replace(/\\times/g, '×');
      clean = clean.replace(/\\text\{([^}]+)\}/g, '$1');
      clean = clean.replace(/[{}]/g, '');
      clean = clean.replace(/\\/g, '');
      return clean;
    }
  }, [latex]);

  return <span dangerouslySetInnerHTML={{ __html: html }} />;
};

export const AnnotationCanvas: React.FC<AnnotationCanvasProps> = ({
  imageUrl,
  imageWidth,
  imageHeight,
  annotations,
  currentTime,
  selectedId,
  onSelect,
  onMoveAnnotation,
}) => {
  const stageRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState<{
    id: string;
    startClientX: number;
    startClientY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const handlePointerDown = (e: React.PointerEvent, ann: AnnotationItem) => {
    e.stopPropagation();
    onSelect(ann.id);
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setDragging({
      id: ann.id,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: ann.x,
      origY: ann.y,
    });
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    if (!dragging || !stageRef.current) return;
    const rect = stageRef.current.getBoundingClientRect();
    const dxPct = ((e.clientX - dragging.startClientX) / rect.width) * 100;
    const dyPct = ((e.clientY - dragging.startClientY) / rect.height) * 100;
    const nextX = Math.max(0, Math.min(96, Math.round((dragging.origX + dxPct) * 10) / 10));
    const nextY = Math.max(0, Math.min(96, Math.round((dragging.origY + dyPct) * 10) / 10));
    onMoveAnnotation(dragging.id, nextX, nextY);
  };

  const handlePointerUp = () => {
    setDragging(null);
  };

  return (
    <div
      ref={stageRef}
      onClick={() => onSelect(null)}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      className="relative w-full overflow-hidden rounded-2xl border border-slate-300/80 bg-white shadow-md select-none transition-shadow"
      style={{ aspectRatio: `${imageWidth} / ${imageHeight}`, containerType: 'inline-size' }}
    >
      {/* Background Question Slide */}
      <img
        src={imageUrl}
        alt="Question Slide"
        className="absolute inset-0 w-full h-full object-fill pointer-events-none"
      />

      {/* SVG Layer for Highlights, Underlines, Circles, Arrows, Diagrams */}
      <svg
        viewBox="0 0 1000 1000"
        preserveAspectRatio="none"
        className="absolute inset-0 w-full h-full pointer-events-none"
      >
        {annotations.map((ann) => {
          const dur = Math.max(0.15, ann.endTime - ann.startTime);
          const rawP = clamp01((currentTime - ann.startTime) / dur);
          const isSelected = selectedId === ann.id;
          const p = isSelected && rawP <= 0 ? 1 : rawP;
          if (p <= 0) return null;

          const x = ann.x * 10;
          const y = ann.y * 10;
          const w = (ann.width ?? 25) * 10;
          const h = (ann.height ?? 6) * 10;
          const x2 = ann.x2 != null ? ann.x2 * 10 : x + w;
          const y2 = ann.y2 != null ? ann.y2 * 10 : y;

          if (ann.type === 'highlight') {
            return (
              <rect
                key={ann.id}
                x={x}
                y={y}
                width={w * p}
                height={h}
                rx={6}
                fill={ann.color || '#facc15'}
                fillOpacity={0.4}
              />
            );
          }

          if (ann.type === 'underline') {
            const len = Math.hypot(x2 - x, y2 - y) + 20;
            return (
              <path
                key={ann.id}
                d={`M ${x} ${y} Q ${(x + x2) / 2} ${y + 6} ${x2} ${y2}`}
                stroke={ann.color || '#dc2626'}
                strokeWidth={(ann.strokeWidth || 3) * 1.3}
                strokeLinecap="round"
                fill="none"
                strokeDasharray={len}
                strokeDashoffset={len * (1 - p)}
              />
            );
          }

          if (ann.type === 'circle') {
            const rx = Math.max(12, w / 2);
            const ry = Math.max(12, h / 2);
            const approxLen = Math.PI * (3 * (rx + ry) - Math.sqrt((3 * rx + ry) * (rx + 3 * ry)));
            return (
              <ellipse
                key={ann.id}
                cx={x + w / 2}
                cy={y + h / 2}
                rx={rx}
                ry={ry}
                stroke={ann.color || '#16a34a'}
                strokeWidth={(ann.strokeWidth || 3) * 1.3}
                fill="none"
                strokeDasharray={approxLen}
                strokeDashoffset={approxLen * (1 - p)}
              />
            );
          }

          if (ann.type === 'arrow') {
            const len = Math.hypot(x2 - x, y2 - y) || 1;
            const angle = Math.atan2(y2 - y, x2 - x);
            const headLen = 18;
            const hx1 = x2 - headLen * Math.cos(angle - Math.PI / 6);
            const hy1 = y2 - headLen * Math.sin(angle - Math.PI / 6);
            const hx2 = x2 - headLen * Math.cos(angle + Math.PI / 6);
            const hy2 = y2 - headLen * Math.sin(angle + Math.PI / 6);
            return (
              <g key={ann.id}>
                <line
                  x1={x}
                  y1={y}
                  x2={x2}
                  y2={y2}
                  stroke={ann.color || '#dc2626'}
                  strokeWidth={(ann.strokeWidth || 3) * 1.3}
                  strokeLinecap="round"
                  strokeDasharray={len}
                  strokeDashoffset={len * (1 - p)}
                />
                {p > 0.85 && (
                  <polyline
                    points={`${hx1},${hy1} ${x2},${y2} ${hx2},${hy2}`}
                    stroke={ann.color || '#dc2626'}
                    strokeWidth={(ann.strokeWidth || 3) * 1.3}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    fill="none"
                    opacity={(p - 0.85) / 0.15}
                  />
                )}
              </g>
            );
          }

          if (ann.type === 'diagram') {
            return (
              <svg
                key={ann.id}
                x={x}
                y={y}
                width={w}
                height={h}
                viewBox="0 0 100 100"
                style={{ color: ann.color || '#7c3aed', opacity: p }}
                dangerouslySetInnerHTML={{ __html: ann.content || '' }}
              />
            );
          }

          return null;
        })}
      </svg>

      {/* HTML Layer for Equations, Handwritten Text, and Drag Bounding Box */}
      <div className="absolute inset-0">
        {annotations.map((ann) => {
          const dur = Math.max(0.15, ann.endTime - ann.startTime);
          const rawP = clamp01((currentTime - ann.startTime) / dur);
          const isSelected = selectedId === ann.id;
          const p = rawP;
          const isHtmlType = ann.type === 'equation' || ann.type === 'text';

          if (!isHtmlType && !isSelected && p <= 0) return null;

          if (isHtmlType) {
            if (p <= 0 && !isSelected) return null;
            const visibleP = p > 0 ? p : isSelected ? 1 : 0;
            const isWriting = p > 0 && p < 0.99;

            return (
              <div
                key={ann.id}
                onPointerDown={(e) => handlePointerDown(e, ann)}
                onClick={(e) => e.stopPropagation()}
                style={{
                  left: `${ann.x}%`,
                  top: `${ann.y}%`,
                  maxWidth: `${Math.max(15, 97 - ann.x)}%`,
                  color: ann.color || '#1d4ed8',
                  fontSize: `clamp(11px, ${(ann.fontSize || 20) * 0.1}cqw, ${(ann.fontSize || 20) * 1.15}px)`,
                  opacity: p > 0 ? 1 : 0.45,
                }}
                className={`absolute cursor-move leading-snug px-1.5 py-0.5 rounded-lg transition-shadow ${
                  ann.type === 'text'
                    ? 'handwriting-font font-bold whitespace-normal break-words'
                    : 'font-semibold tracking-wide whitespace-nowrap'
                } ${
                  isSelected
                    ? 'ring-2 ring-indigo-500 bg-indigo-50/70 shadow-sm'
                    : 'hover:ring-1 hover:ring-indigo-300'
                }`}
              >
                <span
                  style={{
                    display: 'inline-block',
                    clipPath: `inset(-35% ${(1 - visibleP) * 100}% -35% 0%)`,
                  }}
                >
                  {ann.type === 'equation' || /[=\\^_{}]|\b(sqrt|frac)\b/i.test(ann.content) ? (
                    <EquationHtml latex={ann.content} />
                  ) : (
                    ann.content
                  )}
                </span>

                {/* Teacher Pen Stylus Animation */}
                {isWriting && (
                  <div
                    className="absolute pointer-events-none drop-shadow-md z-30 transition-transform"
                    style={{
                      left: `${visibleP * 100}%`,
                      top: '50%',
                      transform: 'translate(-4px, -26px)',
                    }}
                  >
                    <svg viewBox="0 0 28 28" className="w-7 h-7" fill="none">
                      <defs>
                        <linearGradient id="stylusGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                          <stop offset="0%" stopColor="#4f46e5" />
                          <stop offset="60%" stopColor="#818cf8" />
                          <stop offset="100%" stopColor="#ffffff" />
                        </linearGradient>
                      </defs>
                      <path
                        d="M4 24L6 17L20 3C20.8 2.2 22.2 2.2 23 3L25 5C25.8 5.8 25.8 7.2 25 8L11 22L4 24Z"
                        fill="url(#stylusGrad)"
                        stroke="#1e1b4b"
                        strokeWidth="1.5"
                        strokeLinejoin="round"
                      />
                      <circle cx="4" cy="24" r="2.5" fill={ann.color || '#4f46e5'} />
                      <circle cx="4" cy="24" r="4" fill={ann.color || '#4f46e5'} opacity="0.3" />
                    </svg>
                  </div>
                )}

                {/* Selected Coordinate Pill */}
                {isSelected && (
                  <div className="absolute -top-5 left-0 px-1.5 py-0.2 rounded bg-indigo-600 text-white text-[9px] font-mono font-bold shadow-xs flex items-center gap-1 pointer-events-none">
                    <span>{ann.stepLabel || ann.type}</span>
                    <span className="opacity-75">({ann.x.toFixed(0)}%, {ann.y.toFixed(0)}%)</span>
                  </div>
                )}
              </div>
            );
          }

          // Drag target bounding box for SVG shapes (highlight, circle, arrow, underline)
          return (
            <div
              key={ann.id}
              onPointerDown={(e) => handlePointerDown(e, ann)}
              onClick={(e) => e.stopPropagation()}
              style={{
                left: `${ann.x}%`,
                top: `${ann.y}%`,
                width: `${ann.width ?? 20}%`,
                height: `${ann.height ?? 6}%`,
              }}
              className={`absolute cursor-move rounded-lg ${
                isSelected
                  ? 'ring-2 ring-indigo-500 bg-indigo-500/15 shadow-sm'
                  : 'hover:ring-1 hover:ring-indigo-300/80'
              }`}
              title={`${ann.type} (drag to reposition)`}
            >
              {isSelected && (
                <div className="absolute -top-5 left-0 px-1.5 py-0.2 rounded bg-indigo-600 text-white text-[9px] font-mono font-bold shadow-xs pointer-events-none">
                  {ann.stepLabel || ann.type}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
