import React, { useEffect, useRef, useState } from 'react';
import {
  Play,
  Pause,
  RotateCcw,
  Plus,
  Trash2,
  ArrowRight,
  SlidersHorizontal,
  Zap,
  FastForward,
  Rewind,
} from 'lucide-react';
import { AnnotationItem, AnnotationType, ProcessResponse } from '../types';
import { AnnotationCanvas } from './AnnotationCanvas';
import { apiUrl } from '../api';

interface PreviewSectionProps {
  data: ProcessResponse;
  annotations: AnnotationItem[];
  onChangeAnnotations: (next: AnnotationItem[]) => void;
  onGoToExport: () => void;
}

const ANNOTATION_TYPES: { type: AnnotationType; label: string; icon: string }[] = [
  { type: 'equation', label: 'Equation (KaTeX)', icon: '📐' },
  { type: 'text', label: 'Handwritten Note', icon: '📝' },
  { type: 'highlight', label: 'Highlight', icon: '🟡' },
  { type: 'underline', label: 'Underline', icon: '〰️' },
  { type: 'arrow', label: 'Arrow', icon: '➡️' },
  { type: 'circle', label: 'Circle Answer', icon: '⭕' },
  { type: 'diagram', label: 'SVG Diagram', icon: '📊' },
];

const PRESET_COLORS = [
  { hex: '#1d4ed8', name: 'Blue' },
  { hex: '#0f766e', name: 'Teal' },
  { hex: '#15803d', name: 'Emerald' },
  { hex: '#7c3aed', name: 'Purple' },
  { hex: '#dc2626', name: 'Crimson' },
  { hex: '#d97706', name: 'Amber' },
];

export const PreviewSection: React.FC<PreviewSectionProps> = ({
  data,
  annotations,
  onChangeAnnotations,
  onGoToExport,
}) => {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [sidebarTab, setSidebarTab] = useState<'annotations' | 'transcript'>('annotations');
  const [selectedId, setSelectedId] = useState<string | null>(annotations[0]?.id ?? null);

  useEffect(() => {
    let rafId = 0;
    const tick = () => {
      if (audioRef.current) {
        setCurrentTime(audioRef.current.currentTime);
        if (!audioRef.current.paused && !audioRef.current.ended) {
          rafId = requestAnimationFrame(tick);
        }
      }
    };
    if (isPlaying) {
      rafId = requestAnimationFrame(tick);
    }
    return () => cancelAnimationFrame(rafId);
  }, [isPlaying]);

  const togglePlay = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      audio.play().catch(() => {});
      setIsPlaying(true);
    } else {
      audio.pause();
      setIsPlaying(false);
    }
  };

  const seekTo = (t: number) => {
    const clamped = Math.max(0, Math.min(data.audio_duration, t));
    if (audioRef.current) {
      audioRef.current.currentTime = clamped;
    }
    setCurrentTime(clamped);
  };

  const changeSpeed = (rate: number) => {
    setPlaybackRate(rate);
    if (audioRef.current) {
      audioRef.current.playbackRate = rate;
    }
  };

  const selected = annotations.find((a) => a.id === selectedId) ?? null;

  const updateAnnotation = (id: string, patch: Partial<AnnotationItem>) => {
    onChangeAnnotations(annotations.map((a) => (a.id === id ? { ...a, ...patch } : a)));
  };

  const handleMoveAnnotation = (id: string, newX: number, newY: number) => {
    updateAnnotation(id, { x: newX, y: newY });
  };

  const handleAddAnnotation = (type: AnnotationType = 'equation') => {
    const newId = `ann_${Date.now().toString().slice(-4)}`;
    const start = Math.round(currentTime * 10) / 10;
    const end = Math.min(data.audio_duration, Math.round((start + 2.5) * 10) / 10);

    const defaultContent =
      type === 'equation'
        ? 'y = mx + c'
        : type === 'text'
        ? 'Key Concept'
        : '';

    const newAnn: AnnotationItem = {
      id: newId,
      type,
      content: defaultContent,
      x: 55,
      y: 20 + (annotations.length % 5) * 8,
      width: 32,
      height: 6,
      x2: null,
      y2: null,
      startTime: start,
      endTime: Math.max(start + 0.6, end),
      color: type === 'circle' ? '#16a34a' : '#1d4ed8',
      fontSize: 22,
      strokeWidth: 3,
      stepLabel: `Step ${annotations.length + 1}`,
    };
    onChangeAnnotations([...annotations, newAnn]);
    setSelectedId(newId);
  };

  const handleDeleteAnnotation = (id: string) => {
    const next = annotations.filter((a) => a.id !== id);
    onChangeAnnotations(next);
    if (selectedId === id) {
      setSelectedId(next[0]?.id ?? null);
    }
  };

  const activeSegment = data.transcript.find(
    (seg) => currentTime >= seg.start && currentTime <= seg.end
  );

  const formatTime = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    const ms = Math.floor((secs % 1) * 10);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}.${ms}`;
  };

  return (
    <div className="max-w-7xl mx-auto space-y-6 animate-fade-in-up">
      {/* Studio Top Bar */}
      <div className="saas-card p-4 sm:p-5 rounded-2xl flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 bg-indigo-500/15 text-indigo-300 px-3 py-1 rounded-full text-xs font-bold mb-1.5 border border-indigo-500/30">
            <Zap className="w-3.5 h-3.5 text-indigo-400" />
            Step 2 of 3 • Whiteboard Studio & Sync
          </div>
          <h2 className="text-xl font-extrabold text-white tracking-tight">
            Preview & Fine-Tune Annotations
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Drag any equation or shape directly on the slide to reposition. Edit formulas, colors, and timings on the right.
          </p>
        </div>

        {/* Quick Add Bar */}
        <div className="flex flex-wrap items-center gap-1.5 bg-slate-900/80 p-1.5 rounded-xl border border-slate-800 self-start sm:self-auto">
          <span className="text-[11px] font-bold text-slate-400 px-2">Add:</span>
          <button
            type="button"
            onClick={() => handleAddAnnotation('equation')}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600/30 text-xs font-semibold text-indigo-300 border border-slate-700 hover:border-indigo-500/50 transition-all"
          >
            📐 Equation
          </button>
          <button
            type="button"
            onClick={() => handleAddAnnotation('text')}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 border border-slate-700 transition-all"
          >
            📝 Note
          </button>
          <button
            type="button"
            onClick={() => handleAddAnnotation('circle')}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-emerald-600/20 text-xs font-semibold text-emerald-300 border border-slate-700 hover:border-emerald-500/40 transition-all"
          >
            ⭕ Circle
          </button>
          <button
            type="button"
            onClick={() => handleAddAnnotation('highlight')}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-amber-600/20 text-xs font-semibold text-amber-300 border border-slate-700 hover:border-amber-500/40 transition-all"
          >
            🟡 Highlight
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Canvas + Player */}
        <div className="lg:col-span-8 space-y-4">
          <div className="saas-card rounded-2xl p-4 sm:p-5">
            <AnnotationCanvas
              imageUrl={apiUrl(data.image_url)}
              imageWidth={data.image_width}
              imageHeight={data.image_height}
              annotations={annotations}
              currentTime={currentTime}
              selectedId={selectedId}
              onSelect={setSelectedId}
              onMoveAnnotation={handleMoveAnnotation}
            />

            <audio
              ref={audioRef}
              src={apiUrl(data.audio_url)}
              onEnded={() => setIsPlaying(false)}
              onPause={() => setIsPlaying(false)}
              onPlay={() => setIsPlaying(true)}
              className="hidden"
            />

            {/* Timeline Scrubbing */}
            <div className="mt-5 space-y-2">
              <div className="flex items-center justify-between text-xs font-mono font-bold">
                <span className="text-indigo-300 bg-indigo-500/15 px-2.5 py-0.5 rounded-md border border-indigo-500/30">
                  {formatTime(currentTime)}
                </span>
                <span className="text-slate-400">{formatTime(data.audio_duration)}</span>
              </div>

              <div className="relative">
                <input
                  type="range"
                  min={0}
                  max={data.audio_duration || 1}
                  step={0.05}
                  value={currentTime}
                  onChange={(e) => seekTo(parseFloat(e.target.value))}
                  className="w-full cursor-pointer"
                />
                <div className="relative h-2 w-full mt-1 pointer-events-none">
                  {annotations.map((ann) => {
                    const leftPct = (ann.startTime / (data.audio_duration || 1)) * 100;
                    return (
                      <div
                        key={ann.id}
                        className="absolute top-0 -translate-x-1/2 w-1.5 h-1.5 rounded-full ring-1 ring-slate-900"
                        style={{
                          left: `${leftPct}%`,
                          backgroundColor: ann.color || '#818cf8',
                        }}
                      />
                    );
                  })}
                </div>
              </div>
            </div>

            {/* Player Controls */}
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-800/80">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => seekTo(currentTime - 5)}
                  className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 flex items-center justify-center transition-colors"
                  title="Rewind 5s"
                >
                  <Rewind className="w-4 h-4" />
                </button>

                <button
                  type="button"
                  onClick={togglePlay}
                  className={`w-11 h-11 rounded-2xl text-white flex items-center justify-center shadow-lg transition-all ${
                    isPlaying
                      ? 'bg-gradient-to-br from-rose-500 to-orange-500 shadow-rose-500/25 hover:scale-105'
                      : 'bg-gradient-to-br from-indigo-500 to-purple-600 shadow-indigo-500/30 hover:scale-105'
                  }`}
                >
                  {isPlaying ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 ml-0.5" />}
                </button>

                <button
                  type="button"
                  onClick={() => seekTo(currentTime + 5)}
                  className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 flex items-center justify-center transition-colors"
                  title="Forward 5s"
                >
                  <FastForward className="w-4 h-4" />
                </button>

                <button
                  type="button"
                  onClick={() => {
                    if (audioRef.current) audioRef.current.pause();
                    setIsPlaying(false);
                    seekTo(0);
                  }}
                  className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white flex items-center justify-center transition-colors ml-1"
                  title="Restart"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 text-xs font-bold">
                {[0.75, 1, 1.25, 1.5].map((rate) => (
                  <button
                    key={rate}
                    type="button"
                    onClick={() => changeSpeed(rate)}
                    className={`px-2 py-1 rounded-lg transition-all ${
                      playbackRate === rate
                        ? 'bg-indigo-600 text-white shadow-xs'
                        : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {rate}x
                  </button>
                ))}
              </div>
            </div>

            {/* Live Teacher Speech Subtitle */}
            <div className="mt-4 rounded-xl bg-slate-900/80 border border-slate-800 p-3 flex items-center gap-3">
              <div className="w-8 h-8 rounded-xl bg-indigo-500/20 border border-indigo-500/30 text-indigo-300 flex items-center justify-center shrink-0">
                🎙️
              </div>
              <div className="min-w-0 flex-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-400">
                  Teacher Explanation
                </span>
                <p className="text-xs text-slate-200 font-medium truncate mt-0.5">
                  {activeSegment ? activeSegment.text : 'Press Play or scrub timeline to preview audio sync...'}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Right: Inspector */}
        <div className="lg:col-span-4 space-y-4">
          <div className="saas-card rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between mb-4 border-b border-slate-800 pb-3">
              <div className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800">
                <button
                  type="button"
                  onClick={() => setSidebarTab('annotations')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
                    sidebarTab === 'annotations'
                      ? 'bg-indigo-600 text-white shadow-xs'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Annotations ({annotations.length})
                </button>
                <button
                  type="button"
                  onClick={() => setSidebarTab('transcript')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
                    sidebarTab === 'transcript'
                      ? 'bg-indigo-600 text-white shadow-xs'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Transcript
                </button>
              </div>

              {sidebarTab === 'annotations' && (
                <button
                  type="button"
                  onClick={() => handleAddAnnotation('equation')}
                  className="inline-flex items-center gap-1 text-xs font-bold text-indigo-300 hover:text-white bg-indigo-500/15 hover:bg-indigo-500/30 px-2.5 py-1.5 rounded-lg border border-indigo-500/30 transition-all"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add
                </button>
              )}
            </div>

            {sidebarTab === 'annotations' && (
              <div className="space-y-4">
                <div className="max-h-48 overflow-y-auto space-y-1.5 pr-1">
                  {annotations.map((ann, idx) => (
                    <div
                      key={ann.id}
                      onClick={() => {
                        setSelectedId(ann.id);
                        seekTo(ann.startTime + 0.2);
                      }}
                      className={`annotation-item flex items-center justify-between px-3 py-2 rounded-xl border text-xs cursor-pointer ${
                        selectedId === ann.id
                          ? 'selected'
                          : 'border-slate-800 text-slate-300'
                      }`}
                    >
                      <div className="truncate pr-2 flex items-center gap-2">
                        <span
                          className="w-2.5 h-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: ann.color || '#818cf8' }}
                        />
                        <span className="font-bold text-white">
                          {idx + 1}. {ann.stepLabel || ann.type}
                        </span>
                        <span className="truncate text-slate-400 text-[11px]">
                          {ann.content || `(${ann.type})`}
                        </span>
                      </div>
                      <span className="font-mono text-[10px] text-indigo-300 shrink-0 bg-slate-900 px-1.5 py-0.5 rounded border border-slate-800">
                        {ann.startTime.toFixed(1)}s
                      </span>
                    </div>
                  ))}
                </div>

                {selected ? (
                  <div className="border-t border-slate-800 pt-4 space-y-3 animate-fade-in-up">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
                        <SlidersHorizontal className="w-3.5 h-3.5" />
                        Edit #{annotations.findIndex((a) => a.id === selected.id) + 1}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleDeleteAnnotation(selected.id)}
                        className="text-xs text-rose-400 hover:text-rose-300 hover:bg-rose-500/10 inline-flex items-center gap-1 px-2 py-1 rounded-lg transition-colors"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        Delete
                      </button>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                          Step Title
                        </label>
                        <input
                          type="text"
                          value={selected.stepLabel || ''}
                          onChange={(e) => updateAnnotation(selected.id, { stepLabel: e.target.value })}
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1.5 text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">Type</label>
                        <select
                          value={selected.type}
                          onChange={(e) =>
                            updateAnnotation(selected.id, { type: e.target.value as AnnotationType })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1.5 text-xs text-white cursor-pointer"
                        >
                          {ANNOTATION_TYPES.map((t) => (
                            <option key={t.type} value={t.type}>
                              {t.icon} {t.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {(selected.type === 'equation' ||
                      selected.type === 'text' ||
                      selected.type === 'diagram') && (
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                          {selected.type === 'equation'
                            ? '📐 KaTeX LaTeX Formula'
                            : selected.type === 'diagram'
                            ? '📊 SVG Markup'
                            : '📝 Text Content'}
                        </label>
                        <textarea
                          rows={2}
                          value={selected.content}
                          onChange={(e) => updateAnnotation(selected.id, { content: e.target.value })}
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1.5 text-xs font-mono text-white focus:outline-none focus:border-indigo-400"
                        />
                      </div>
                    )}

                    <div>
                      <label className="block text-[11px] font-semibold text-slate-400 mb-1">Color</label>
                      <div className="flex items-center gap-1.5">
                        {PRESET_COLORS.map((c) => (
                          <button
                            key={c.hex}
                            type="button"
                            onClick={() => updateAnnotation(selected.id, { color: c.hex })}
                            style={{ backgroundColor: c.hex }}
                            className={`w-6 h-6 rounded-full border-2 transition-transform ${
                              selected.color === c.hex
                                ? 'border-white scale-110'
                                : 'border-slate-700 hover:scale-105'
                            }`}
                            title={c.name}
                          />
                        ))}
                        <input
                          type="color"
                          value={selected.color}
                          onChange={(e) => updateAnnotation(selected.id, { color: e.target.value })}
                          className="w-6 h-6 rounded-full border border-slate-700 cursor-pointer ml-1 bg-transparent"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                          Start (s)
                        </label>
                        <input
                          type="number"
                          step="0.1"
                          min={0}
                          max={data.audio_duration}
                          value={selected.startTime}
                          onChange={(e) =>
                            updateAnnotation(selected.id, {
                              startTime: parseFloat(e.target.value) || 0,
                            })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1.5 text-xs font-mono text-white"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                          End (s)
                        </label>
                        <input
                          type="number"
                          step="0.1"
                          min={0}
                          max={data.audio_duration}
                          value={selected.endTime}
                          onChange={(e) =>
                            updateAnnotation(selected.id, {
                              endTime: parseFloat(e.target.value) || 0.5,
                            })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1.5 text-xs font-mono text-white"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">X (%)</label>
                        <input
                          type="number"
                          step="0.5"
                          min={0}
                          max={100}
                          value={selected.x}
                          onChange={(e) =>
                            updateAnnotation(selected.id, { x: parseFloat(e.target.value) || 0 })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1.5 text-xs font-mono text-white"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-semibold text-slate-400 mb-1">Y (%)</label>
                        <input
                          type="number"
                          step="0.5"
                          min={0}
                          max={100}
                          value={selected.y}
                          onChange={(e) =>
                            updateAnnotation(selected.id, { y: parseFloat(e.target.value) || 0 })
                          }
                          className="w-full rounded-lg border border-slate-700 bg-slate-900/90 px-2 py-1.5 text-xs font-mono text-white"
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500 text-center py-4">
                    Select an annotation to edit its content or timings.
                  </p>
                )}
              </div>
            )}

            {sidebarTab === 'transcript' && (
              <div className="space-y-2">
                <p className="text-xs text-slate-400 mb-2">
                  Click any timestamped segment to seek playback.
                </p>
                <div className="max-h-80 overflow-y-auto space-y-1.5 pr-1">
                  {data.transcript.map((seg, i) => {
                    const active = currentTime >= seg.start && currentTime <= seg.end;
                    return (
                      <button
                        key={i}
                        type="button"
                        onClick={() => seekTo(seg.start)}
                        className={`transcript-item w-full text-left px-3 py-2.5 rounded-xl text-xs flex gap-2 border ${
                          active ? 'active border-indigo-400/50' : 'border-slate-800/80'
                        }`}
                      >
                        <span className="font-mono text-indigo-400 font-bold shrink-0">
                          {seg.start.toFixed(1)}s
                        </span>
                        <span className="text-slate-200 leading-snug">{seg.text}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={onGoToExport}
            className="glow-btn w-full inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-indigo-600 via-indigo-500 to-purple-600 px-5 py-3.5 text-sm font-extrabold text-white shadow-lg shadow-indigo-500/25 hover:scale-[1.01] active:scale-[0.99] transition-all"
          >
            <span>Proceed to Export MP4</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
