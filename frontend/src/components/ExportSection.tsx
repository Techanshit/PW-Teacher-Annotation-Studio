import React, { useState } from 'react';
import {
  Download,
  Film,
  AlertCircle,
  CheckCircle2,
  ArrowLeft,
  Zap,
  Layers,
  Clock,
  Settings2,
} from 'lucide-react';
import { AnnotationItem, ExportResponse } from '../types';
import { apiUrl } from '../api';

interface ExportSectionProps {
  jobId: string;
  audioDuration: number;
  annotations: AnnotationItem[];
  onBackToPreview: () => void;
}

export const ExportSection: React.FC<ExportSectionProps> = ({
  jobId,
  audioDuration,
  annotations,
  onBackToPreview,
}) => {
  const [fps, setFps] = useState(20);
  const [rendering, setRendering] = useState(false);
  const [exportResult, setExportResult] = useState<ExportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleExport = async () => {
    setRendering(true);
    setError(null);
    setExportResult(null);

    try {
      const res = await fetch(apiUrl('/api/export'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_id: jobId,
          annotations,
          fps,
        }),
      });

      if (!res.ok) {
        const rawText = await res.text();
        let detail = `Export failed (${res.status})`;
        try {
          const errData = JSON.parse(rawText);
          if (errData.detail) detail = errData.detail;
        } catch {
          if (rawText.trim()) detail = `${detail}: ${rawText.slice(0, 200)}`;
        }
        throw new Error(detail);
      }

      const data: ExportResponse = await res.json();
      if (!data.video_url || data.file_size_bytes <= 0) {
        throw new Error('Rendered video file is empty or missing.');
      }
      setExportResult(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to export video.');
    } finally {
      setRendering(false);
    }
  };

  const formatBytes = (bytes: number) => {
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6 animate-fade-in-up">
      <div className="saas-card rounded-2xl p-6 sm:p-8 space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-800 pb-5">
          <div>
            <div className="inline-flex items-center gap-2 bg-indigo-500/15 text-indigo-300 px-3 py-1 rounded-full text-xs font-bold mb-2 border border-indigo-500/30">
              <Zap className="w-3.5 h-3.5 text-indigo-400" />
              Step 3 of 3 • Video Export
            </div>
            <h2 className="text-2xl font-extrabold text-white tracking-tight">
              Render & Export MP4 Lesson
            </h2>
            <p className="text-xs text-slate-400 mt-1 max-w-xl">
              Renders progressive KaTeX and handwriting animations over your uploaded slide and muxes your teacher audio into a crisp H.264 MP4 video.
            </p>
          </div>
          <button
            type="button"
            onClick={onBackToPreview}
            className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 px-3.5 py-2 rounded-xl transition-colors self-start sm:self-auto border border-slate-700"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Studio
          </button>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="saas-subcard rounded-xl p-4">
            <div className="flex items-center gap-2 text-xs font-bold text-indigo-400 mb-1">
              <Layers className="w-3.5 h-3.5" /> Annotations
            </div>
            <div className="text-2xl font-extrabold text-white">{annotations.length} items</div>
            <p className="text-[11px] text-slate-500 mt-0.5">Synchronized strokes</p>
          </div>

          <div className="saas-subcard rounded-xl p-4">
            <div className="flex items-center gap-2 text-xs font-bold text-purple-400 mb-1">
              <Clock className="w-3.5 h-3.5" /> Duration
            </div>
            <div className="text-2xl font-extrabold text-white">{audioDuration.toFixed(1)}s</div>
            <p className="text-[11px] text-slate-500 mt-0.5">Original teacher audio</p>
          </div>

          <div className="saas-subcard rounded-xl p-4">
            <div className="flex items-center gap-2 text-xs font-bold text-emerald-400 mb-1">
              <Settings2 className="w-3.5 h-3.5" /> Frame Rate
            </div>
            <select
              value={fps}
              onChange={(e) => setFps(Number(e.target.value))}
              disabled={rendering}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-bold text-white cursor-pointer focus:outline-none focus:border-emerald-400"
            >
              <option value={15}>15 FPS (Fastest)</option>
              <option value={20}>20 FPS (Recommended)</option>
              <option value={24}>24 FPS (Smooth)</option>
              <option value={30}>30 FPS (Ultra Smooth)</option>
            </select>
          </div>
        </div>

        {/* Error */}
        {error && (
          <div className="flex items-start gap-3 rounded-xl bg-rose-950/40 border border-rose-500/30 p-4 text-xs text-rose-200 animate-fade-in-up">
            <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold text-rose-100 mb-0.5">Video Export Failed</p>
              <p className="leading-relaxed text-rose-200/90">{error}</p>
            </div>
          </div>
        )}

        {/* Export Trigger */}
        <div className="pt-2">
          {!rendering ? (
            <button
              type="button"
              onClick={handleExport}
              className="glow-btn inline-flex items-center gap-2.5 rounded-xl bg-gradient-to-r from-indigo-600 via-indigo-500 to-purple-600 px-8 py-3.5 text-sm font-extrabold text-white shadow-lg shadow-indigo-500/25 hover:scale-[1.02] active:scale-[0.98] transition-all"
            >
              <Film className="w-4 h-4" />
              <span>{exportResult ? 'Re-Render MP4 Video' : 'Generate MP4 Video'}</span>
            </button>
          ) : (
            <div className="rounded-xl bg-indigo-950/40 border border-indigo-500/30 p-5 space-y-3 animate-fade-in-up">
              <div className="flex items-center gap-3">
                <div className="w-6 h-6 border-2 border-indigo-400 border-t-transparent rounded-full animate-spin shrink-0" />
                <div>
                  <p className="font-bold text-white text-sm">Rendering MP4 Video...</p>
                  <p className="text-xs text-indigo-300 mt-0.5">
                    Capturing frames & muxing H.264 video with teacher audio
                  </p>
                </div>
              </div>
              <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
                <div className="h-full bg-gradient-to-r from-indigo-500 to-purple-500 rounded-full animate-pulse w-4/5" />
              </div>
            </div>
          )}
        </div>

        {/* Result & Video Player */}
        {exportResult && (
          <div className="border-t border-slate-800 pt-6 space-y-4 animate-fade-in-up">
            <div className="flex flex-wrap items-center justify-between gap-3 bg-emerald-950/30 border border-emerald-500/30 rounded-2xl p-4">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-emerald-500/20 border border-emerald-500/40 text-emerald-400 flex items-center justify-center shrink-0">
                  <CheckCircle2 className="w-5 h-5" />
                </div>
                <div>
                  <p className="font-extrabold text-emerald-200 text-sm">MP4 Lesson Ready!</p>
                  <p className="text-xs text-emerald-400/80">
                    Duration: {exportResult.duration.toFixed(1)}s • Size: {formatBytes(exportResult.file_size_bytes)}
                  </p>
                </div>
              </div>

              <a
                href={apiUrl(exportResult.video_url)}
                download={`pw_lesson_${jobId}.mp4`}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 px-5 py-2.5 text-xs font-bold text-white shadow-lg shadow-emerald-500/20 hover:scale-105 active:scale-95 transition-all"
              >
                <Download className="w-4 h-4" />
                Download MP4
              </a>
            </div>

            <div className="rounded-2xl overflow-hidden border border-slate-700 shadow-2xl bg-black">
              <video
                key={exportResult.video_url}
                controls
                autoPlay
                src={apiUrl(exportResult.video_url)}
                className="w-full max-h-[500px]"
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
