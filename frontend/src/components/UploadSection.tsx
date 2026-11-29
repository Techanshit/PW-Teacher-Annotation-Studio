import React, { useRef, useState } from 'react';
import {
  Upload,
  Image as ImageIcon,
  Volume2,
  Sparkles,
  AlertCircle,
  KeyRound,
  Zap,
  X,
  FileCheck2,
  CheckCircle2,
  Settings,
} from 'lucide-react';
import { ProcessResponse } from '../types';
import { apiUrl } from '../api';

interface UploadSectionProps {
  geminiConfigured: boolean;
  groqConfigured: boolean;
  activeProvider: 'gemini' | 'groq';
  onOpenSettings: () => void;
  onProcessed: (data: ProcessResponse) => void;
}

export const UploadSection: React.FC<UploadSectionProps> = ({
  geminiConfigured,
  groqConfigured,
  activeProvider,
  onOpenSettings,
  onProcessed,
}) => {
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioPreview, setAudioPreview] = useState<string | null>(null);

  const [dragImage, setDragImage] = useState(false);
  const [dragAudio, setDragAudio] = useState(false);

  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const isAiConfigured = geminiConfigured || groqConfigured;

  const setSelectedImage = (file: File) => {
    setImageFile(file);
    setImagePreview(URL.createObjectURL(file));
    setError(null);
  };

  const setSelectedAudio = (file: File) => {
    setAudioFile(file);
    setAudioPreview(URL.createObjectURL(file));
    setError(null);
  };

  const handleImageChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) setSelectedImage(file);
  };

  const handleAudioChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) setSelectedAudio(file);
  };

  const handleDropImage = (e: React.DragEvent) => {
    e.preventDefault();
    setDragImage(false);
    const file = e.dataTransfer.files?.[0];
    if (file && file.type.startsWith('image/')) {
      setSelectedImage(file);
    } else if (file) {
      setError('Please drop a valid PNG or JPG image file.');
    }
  };

  const handleDropAudio = (e: React.DragEvent) => {
    e.preventDefault();
    setDragAudio(false);
    const file = e.dataTransfer.files?.[0];
    if (file && (file.type.startsWith('audio/') || /\.(mp3|wav|m4a|ogg)$/i.test(file.name))) {
      setSelectedAudio(file);
    } else if (file) {
      setError('Please drop a valid MP3, WAV, M4A, or OGG audio file.');
    }
  };

  const handleCancel = () => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setLoading(false);
    setStatusText('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!imageFile || !audioFile) {
      setError('Please upload both a question slide image (PNG/JPG) and a teacher audio recording (MP3/WAV).');
      return;
    }

    if (!isAiConfigured) {
      setError('AI API Key required. Please configure your Gemini or Groq key in AI Settings before processing.');
      onOpenSettings();
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setStatusText(
      `Transcribing audio with Whisper & analyzing slide with ${
        activeProvider === 'groq' ? 'Groq' : 'Google Gemini'
      }...`
    );

    try {
      const formData = new FormData();
      formData.append('image', imageFile);
      formData.append('audio', audioFile);
      formData.append('provider', activeProvider);

      const res = await fetch(apiUrl('/api/process'), {
        method: 'POST',
        body: formData,
        signal: controller.signal,
      });

      if (!res.ok) {
        const rawText = await res.text();
        let detail = `Server error (${res.status})`;
        try {
          const errData = JSON.parse(rawText);
          if (errData.detail) detail = errData.detail;
        } catch {
          if (rawText.trim()) detail = `${detail}: ${rawText.slice(0, 200)}`;
        }
        throw new Error(detail);
      }

      const data: ProcessResponse = await res.json();
      onProcessed(data);
    } catch (err: unknown) {
      if (err instanceof Error && err.name === 'AbortError') {
        setError('Processing cancelled.');
      } else {
        setError(err instanceof Error ? err.message : 'Failed to process lesson materials.');
      }
    } finally {
      abortRef.current = null;
      setLoading(false);
      setStatusText('');
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6 animate-fade-in-up">
      {/* AI Configuration Status Banner */}
      {!isAiConfigured && (
        <div className="rounded-2xl p-4 sm:p-5 border border-amber-500/30 bg-amber-950/30 backdrop-blur-md flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/20 border border-amber-500/30 text-amber-400 flex items-center justify-center shrink-0">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-amber-200">AI API Key Setup Required</h3>
              <p className="text-xs text-amber-200/75 mt-0.5 leading-relaxed">
                To analyze your question slide visually and synchronize formulas with your voice, configure a free Google Gemini or Groq API key.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenSettings}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold text-slate-950 bg-amber-400 hover:bg-amber-300 transition-colors shrink-0 shadow-lg shadow-amber-500/10"
          >
            <Settings className="w-3.5 h-3.5" />
            Configure AI Key
          </button>
        </div>
      )}

      {/* Main Upload Card */}
      <div className="saas-card rounded-2xl p-6 sm:p-8">
        <div className="mb-7">
          <div className="inline-flex items-center gap-2 bg-indigo-500/15 text-indigo-300 px-3 py-1 rounded-full text-xs font-bold mb-3 border border-indigo-500/30">
            <Zap className="w-3.5 h-3.5 text-indigo-400" />
            Step 1 of 3 • Universal Lesson Upload
          </div>
          <h2 className="text-2xl font-extrabold text-white tracking-tight mb-2">
            Upload Any Question Slide & Teacher Audio
          </h2>
          <p className="text-sm text-slate-400 max-w-2xl leading-relaxed">
            Works for any subject—Mathematics, Physics, Chemistry, Biology, or General Studies. Whisper transcribes your explanation and AI generates synchronized KaTeX annotations over your slide.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Image Dropzone */}
            <div className="flex flex-col">
              <div className="flex items-center justify-between mb-2.5">
                <label className="text-xs font-bold text-slate-300 flex items-center gap-2 uppercase tracking-wider">
                  <span className="w-5 h-5 rounded-md bg-indigo-500/20 text-indigo-400 flex items-center justify-center">
                    <ImageIcon className="w-3 h-3" />
                  </span>
                  Question Image
                  <span className="text-slate-500 font-normal lowercase">(png / jpg)</span>
                </label>
                {imageFile && (
                  <button
                    type="button"
                    onClick={() => {
                      setImageFile(null);
                      setImagePreview(null);
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 flex items-center gap-1 font-medium"
                  >
                    <X className="w-3 h-3" /> Remove
                  </button>
                )}
              </div>

              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragImage(true);
                }}
                onDragLeave={() => setDragImage(false)}
                onDrop={handleDropImage}
                className={`relative flex-1 flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-6 cursor-pointer min-h-[240px] ${
                  dragImage ? 'drag-active' : ''
                } ${
                  imagePreview
                    ? 'border-indigo-400/70 bg-indigo-950/25'
                    : 'dropzone-dark'
                }`}
              >
                {imagePreview ? (
                  <div className="w-full flex flex-col items-center gap-3">
                    <img
                      src={imagePreview}
                      alt="Uploaded question slide"
                      className="max-h-36 rounded-xl object-contain border border-slate-700 bg-white shadow-md"
                    />
                    <span className="inline-flex items-center gap-1.5 bg-slate-900/90 text-indigo-300 px-3 py-1 rounded-full text-xs font-semibold border border-indigo-500/30 max-w-full truncate">
                      <FileCheck2 className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                      <span className="truncate">{imageFile?.name}</span>
                    </span>
                    <span className="text-[11px] text-indigo-400 hover:underline">
                      Click or drop to replace
                    </span>
                  </div>
                ) : (
                  <div className="text-center p-2">
                    <div className="w-14 h-14 rounded-2xl bg-indigo-500/15 border border-indigo-500/25 text-indigo-400 flex items-center justify-center mx-auto mb-3">
                      <Upload className="w-6 h-6" />
                    </div>
                    <p className="text-sm font-bold text-slate-200">
                      Drop question slide or click to browse
                    </p>
                    <p className="text-xs text-slate-500 mt-1">
                      Supports PNG, JPG, JPEG (any resolution)
                    </p>
                  </div>
                )}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/jpg"
                  onChange={handleImageChange}
                  className="hidden"
                />
              </label>
            </div>

            {/* Audio Dropzone */}
            <div className="flex flex-col">
              <div className="flex items-center justify-between mb-2.5">
                <label className="text-xs font-bold text-slate-300 flex items-center gap-2 uppercase tracking-wider">
                  <span className="w-5 h-5 rounded-md bg-purple-500/20 text-purple-400 flex items-center justify-center">
                    <Volume2 className="w-3 h-3" />
                  </span>
                  Teacher Audio
                  <span className="text-slate-500 font-normal lowercase">(mp3 / wav)</span>
                </label>
                {audioFile && (
                  <button
                    type="button"
                    onClick={() => {
                      setAudioFile(null);
                      setAudioPreview(null);
                    }}
                    className="text-[11px] text-rose-400 hover:text-rose-300 flex items-center gap-1 font-medium"
                  >
                    <X className="w-3 h-3" /> Remove
                  </button>
                )}
              </div>

              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragAudio(true);
                }}
                onDragLeave={() => setDragAudio(false)}
                onDrop={handleDropAudio}
                className={`relative flex-1 flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-6 cursor-pointer min-h-[240px] ${
                  dragAudio ? 'drag-active' : ''
                } ${
                  audioPreview
                    ? 'border-purple-400/70 bg-purple-950/25'
                    : 'dropzone-dark'
                }`}
              >
                {audioPreview ? (
                  <div
                    className="w-full flex flex-col items-center gap-3"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-purple-500 to-indigo-600 text-white flex items-center justify-center shadow-lg shadow-purple-500/20">
                      <Volume2 className="w-6 h-6" />
                    </div>
                    <span className="inline-flex items-center gap-1.5 bg-slate-900/90 text-purple-300 px-3 py-1 rounded-full text-xs font-semibold border border-purple-500/30 max-w-full truncate">
                      <FileCheck2 className="w-3.5 h-3.5 text-purple-400 shrink-0" />
                      <span className="truncate">{audioFile?.name}</span>
                    </span>
                    <audio controls src={audioPreview} className="w-full h-8 max-w-[260px]" />
                    <span
                      onClick={() => document.getElementById('audio-input-file')?.click()}
                      className="text-[11px] text-purple-400 hover:underline cursor-pointer"
                    >
                      Click to replace audio
                    </span>
                  </div>
                ) : (
                  <div className="text-center p-2">
                    <div className="w-14 h-14 rounded-2xl bg-purple-500/15 border border-purple-500/25 text-purple-400 flex items-center justify-center mx-auto mb-3">
                      <Upload className="w-6 h-6" />
                    </div>
                    <p className="text-sm font-bold text-slate-200">
                      Drop teacher audio or click to browse
                    </p>
                    <p className="text-xs text-slate-500 mt-1">
                      Supports MP3, WAV, M4A, OGG
                    </p>
                  </div>
                )}
                <input
                  id="audio-input-file"
                  type="file"
                  accept="audio/*,.mp3,.wav,.m4a,.ogg"
                  onChange={handleAudioChange}
                  className="hidden"
                />
              </label>
            </div>
          </div>

          {/* Active AI Engine Summary Row */}
          <div className="saas-subcard rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 text-xs">
              {isAiConfigured ? (
                <>
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span className="text-slate-300">
                    Active AI Engine:{' '}
                    <strong className="text-white">
                      {activeProvider === 'groq' ? 'Groq Cloud' : 'Google Gemini Multimodal'}
                    </strong>
                  </span>
                </>
              ) : (
                <>
                  <AlertCircle className="w-4 h-4 text-amber-400 shrink-0" />
                  <span className="text-amber-200">No AI API key configured yet</span>
                </>
              )}
            </div>
            <button
              type="button"
              onClick={onOpenSettings}
              className="text-xs font-semibold text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1"
            >
              <Settings className="w-3.5 h-3.5" />
              {isAiConfigured ? 'Change Provider / Key' : 'Add API Key'}
            </button>
          </div>

          {/* Error Alert */}
          {error && (
            <div className="flex items-start gap-3 rounded-xl bg-rose-950/40 border border-rose-500/30 p-4 text-xs text-rose-200 animate-fade-in-up">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-bold text-rose-100 mb-0.5">Could not process lesson</p>
                <p className="leading-relaxed text-rose-200/90">{error}</p>
              </div>
            </div>
          )}

          {/* Processing Indicator */}
          {loading && (
            <div className="rounded-xl bg-indigo-950/40 border border-indigo-500/30 p-4 animate-fade-in-up space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-5 h-5 border-2 border-indigo-400 border-t-transparent rounded-full animate-spin shrink-0" />
                  <div>
                    <p className="font-bold text-white text-xs">Processing your lesson...</p>
                    <p className="text-[11px] text-indigo-300 mt-0.5">{statusText}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleCancel}
                  className="px-3 py-1 rounded-lg text-xs font-bold text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors"
                >
                  Cancel
                </button>
              </div>
              <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                <div className="h-full bg-gradient-to-r from-indigo-500 to-purple-500 rounded-full animate-pulse w-2/3" />
              </div>
            </div>
          )}

          {/* Submit */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
            <span className="text-xs text-slate-400">
              {imageFile && audioFile
                ? '✓ Both files uploaded and ready'
                : 'Upload both image and audio to proceed'}
            </span>
            <button
              type="submit"
              disabled={loading || !imageFile || !audioFile}
              className="glow-btn inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-indigo-600 via-indigo-500 to-purple-600 px-7 py-3 text-sm font-extrabold text-white shadow-lg shadow-indigo-500/25 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:scale-100 transition-all"
            >
              <Sparkles className="w-4 h-4" />
              {loading ? 'Generating Annotations...' : 'Generate Synchronized Lesson'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
