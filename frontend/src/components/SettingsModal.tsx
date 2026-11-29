import React, { useEffect, useState } from 'react';
import {
  X,
  KeyRound,
  CheckCircle2,
  AlertCircle,
  ExternalLink,
  Sparkles,
  Zap,
  Eye,
  EyeOff,
  ShieldCheck,
} from 'lucide-react';
import { apiUrl, parseJsonResponse } from '../api';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  geminiConfigured: boolean;
  groqConfigured: boolean;
  activeProvider: 'gemini' | 'groq';
  onSaved: (state: {
    gemini_configured: boolean;
    groq_configured: boolean;
    active_provider: 'gemini' | 'groq';
  }) => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  geminiConfigured,
  groqConfigured,
  activeProvider,
  onSaved,
}) => {
  const [provider, setProvider] = useState<'gemini' | 'groq'>(activeProvider);
  const [apiKey, setApiKey] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  useEffect(() => {
    if (isOpen) {
      setProvider(activeProvider);
      setStatus(null);
    }
  }, [isOpen, activeProvider]);

  if (!isOpen) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatus(null);

    try {
      const res = await fetch(apiUrl('/api/settings'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider,
          api_key: apiKey.trim(),
        }),
      });

      const data = await parseJsonResponse<{
        gemini_configured: boolean;
        groq_configured: boolean;
        active_provider: 'gemini' | 'groq';
        message: string;
      }>(res);

      setStatus({ type: 'success', text: data.message || 'API configuration verified and saved.' });
      setApiKey('');
      onSaved({
        gemini_configured: data.gemini_configured,
        groq_configured: data.groq_configured,
        active_provider: data.active_provider,
      });
    } catch (err: unknown) {
      setStatus({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to reach backend server.',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-fade-in-up">
      <div className="saas-card w-full max-w-lg rounded-2xl p-6 sm:p-7 relative border border-indigo-500/20 shadow-2xl">
        <button
          type="button"
          onClick={onClose}
          className="absolute top-5 right-5 w-8 h-8 rounded-lg bg-slate-800/80 hover:bg-slate-700 text-slate-400 hover:text-white flex items-center justify-center transition-colors"
        >
          <X className="w-4 h-4" />
        </button>

        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/20 border border-indigo-500/30 text-indigo-400 flex items-center justify-center">
            <KeyRound className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-lg font-bold text-white">AI Provider Configuration</h3>
            <p className="text-xs text-slate-400">
              Stored securely in backend environment variables
            </p>
          </div>
        </div>

        {/* Why API key is needed */}
        <div className="rounded-xl bg-indigo-950/40 border border-indigo-500/20 p-3.5 mb-5 text-xs text-slate-300 leading-relaxed">
          <span className="font-semibold text-indigo-300">Why is an API key required?</span>{' '}
          Speech transcription runs locally via Whisper, while your AI provider visually analyzes the uploaded question slide, extracts mathematical formulas, and aligns handwriting strokes with your voice.
        </div>

        <form onSubmit={handleSave} className="space-y-5">
          {/* Provider Selector */}
          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() => {
                setProvider('gemini');
                setStatus(null);
              }}
              className={`p-3.5 rounded-xl border text-left transition-all ${
                provider === 'gemini'
                  ? 'bg-indigo-600/20 border-indigo-400 ring-1 ring-indigo-400/50'
                  : 'bg-slate-900/60 border-slate-700/60 hover:border-slate-600'
              }`}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs font-bold text-white flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                  Google Gemini
                </span>
                {geminiConfigured && (
                  <span className="w-2 h-2 rounded-full bg-emerald-400" title="Configured" />
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                Multimodal Vision • Best for diagrams & slides
              </p>
            </button>

            <button
              type="button"
              onClick={() => {
                setProvider('groq');
                setStatus(null);
              }}
              className={`p-3.5 rounded-xl border text-left transition-all ${
                provider === 'groq'
                  ? 'bg-purple-600/20 border-purple-400 ring-1 ring-purple-400/50'
                  : 'bg-slate-900/60 border-slate-700/60 hover:border-slate-600'
              }`}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs font-bold text-white flex items-center gap-1.5">
                  <Zap className="w-3.5 h-3.5 text-purple-400" />
                  Groq Cloud
                </span>
                {groqConfigured && (
                  <span className="w-2 h-2 rounded-full bg-emerald-400" title="Configured" />
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                Ultra-fast GPT-OSS 120B • Auto layout analysis
              </p>
            </button>
          </div>

          {/* API Key Input */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-slate-300">
                {provider === 'gemini' ? 'Google Gemini API Key' : 'Groq API Key'}
              </label>
              <a
                href={
                  provider === 'gemini'
                    ? 'https://aistudio.google.com/apikey'
                    : 'https://console.groq.com/keys'
                }
                target="_blank"
                rel="noreferrer"
                className="text-[11px] text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1 font-medium"
              >
                Get free {provider === 'gemini' ? 'Gemini' : 'Groq'} key
                <ExternalLink className="w-3 h-3" />
              </a>
            </div>

            <div className="relative">
              <input
                type={showKey ? 'text' : 'password'}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  (provider === 'gemini' && geminiConfigured) ||
                  (provider === 'groq' && groqConfigured)
                    ? '•••••••••••••••••••••• (Key saved — enter new to replace)'
                    : provider === 'gemini'
                    ? 'AIzaSy...'
                    : 'gsk_...'
                }
                className="w-full rounded-xl border border-slate-700 bg-slate-900/80 pl-3.5 pr-10 py-2.5 text-xs font-mono text-white placeholder:text-slate-500 focus:outline-none focus:border-indigo-400 focus:ring-1 focus:ring-indigo-400"
              />
              <button
                type="button"
                onClick={() => setShowKey((s) => !s)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              >
                {showKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <p className="text-[11px] text-slate-500 mt-1.5 flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
              Your key is validated and written directly to <code className="text-slate-400">backend/.env</code>.
            </p>
          </div>

          {status && (
            <div
              className={`rounded-xl p-3 text-xs flex items-start gap-2.5 border ${
                status.type === 'success'
                  ? 'bg-emerald-950/50 border-emerald-500/30 text-emerald-300'
                  : 'bg-red-950/50 border-red-500/30 text-red-300'
              }`}
            >
              {status.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400 mt-0.5" />
              ) : (
                <AlertCircle className="w-4 h-4 shrink-0 text-red-400 mt-0.5" />
              )}
              <span>{status.text}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 transition-colors"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={saving}
              className="glow-btn px-5 py-2 rounded-xl text-xs font-bold text-white bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 disabled:opacity-50"
            >
              {saving ? 'Verifying...' : apiKey.trim() ? 'Verify & Save Key' : 'Set Active Provider'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
