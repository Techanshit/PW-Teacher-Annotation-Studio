import { useEffect, useState } from 'react';
import {
  PenTool,
  UploadCloud,
  Eye,
  Film,
  Settings,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
} from 'lucide-react';
import { apiUrl } from './api';
import { AnnotationItem, ProcessResponse } from './types';
import { UploadSection } from './components/UploadSection';
import { PreviewSection } from './components/PreviewSection';
import { ExportSection } from './components/ExportSection';
import { SettingsModal } from './components/SettingsModal';

type Tab = 'upload' | 'preview' | 'export';

export function App() {
  const [activeTab, setActiveTab] = useState<Tab>('upload');
  const [geminiConfigured, setGeminiConfigured] = useState(false);
  const [groqConfigured, setGroqConfigured] = useState(false);
  const [activeProvider, setActiveProvider] = useState<'gemini' | 'groq'>('gemini');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [loadingDemo, setLoadingDemo] = useState(false);

  const [processData, setProcessData] = useState<ProcessResponse | null>(null);
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);

  const fetchSettings = () => {
    fetch(apiUrl('/api/settings'))
      .then((r) => r.json())
      .then((d) => {
        setGeminiConfigured(Boolean(d.gemini_configured));
        setGroqConfigured(Boolean(d.groq_configured));
        if (d.active_provider === 'groq' || d.active_provider === 'gemini') {
          setActiveProvider(d.active_provider);
        }
      })
      .catch(() => {});
  };

  useEffect(() => {
    fetchSettings();
  }, []);

  const isAnyAiConfigured = geminiConfigured || groqConfigured;

  const handleProcessed = (data: ProcessResponse) => {
    setProcessData(data);
    setAnnotations(data.annotations);
    setActiveTab('preview');
  };

  const handleLoadOptionalDemo = async () => {
    setLoadingDemo(true);
    try {
      const res = await fetch(apiUrl('/api/demo'));
      if (!res.ok) throw new Error('Demo unavailable');
      const data: ProcessResponse = await res.json();
      handleProcessed(data);
    } catch {
      // ignore
    } finally {
      setLoadingDemo(false);
    }
  };

  const steps: { id: Tab; label: string; icon: typeof UploadCloud; disabled: boolean; step: number }[] = [
    { id: 'upload', label: 'Upload', icon: UploadCloud, disabled: false, step: 1 },
    { id: 'preview', label: 'Studio & Sync', icon: Eye, disabled: !processData, step: 2 },
    { id: 'export', label: 'Export MP4', icon: Film, disabled: !processData, step: 3 },
  ];

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top SaaS Navigation */}
      <header className="saas-panel sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          {/* Brand */}
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 via-indigo-600 to-purple-600 text-white flex items-center justify-center shadow-lg shadow-indigo-500/25 ring-1 ring-white/10">
              <PenTool className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-sm sm:text-base font-extrabold text-white tracking-tight">
                  PW Teacher Annotation Studio
                </h1>
                <span className="hidden lg:inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                  AI Video Generator
                </span>
              </div>
              <p className="text-[11px] text-slate-400 font-medium hidden sm:block">
                Whisper Transcription • Multimodal Vision • KaTeX Handwriting • MP4
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {/* AI Provider Settings Pill */}
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold border transition-all ${
                isAnyAiConfigured
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/20'
                  : 'bg-amber-500/15 text-amber-300 border-amber-500/40 hover:bg-amber-500/25'
              }`}
              title="Configure Gemini or Groq API Key"
            >
              {isAnyAiConfigured ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
              ) : (
                <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
              )}
              <span className="hidden md:inline">
                {isAnyAiConfigured
                  ? `AI: ${activeProvider === 'groq' ? 'Groq' : 'Gemini'}`
                  : 'Setup AI Key'}
              </span>
              <Settings className="w-3.5 h-3.5 opacity-70" />
            </button>

            {/* Step Stepper */}
            <nav className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800">
              {steps.map((step) => {
                const Icon = step.icon;
                const isActive = activeTab === step.id;
                const isDone =
                  (step.id === 'upload' && processData) ||
                  (step.id === 'preview' && activeTab === 'export');
                return (
                  <button
                    key={step.id}
                    type="button"
                    disabled={step.disabled}
                    onClick={() => setActiveTab(step.id)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all duration-200 ${
                      isActive
                        ? 'bg-indigo-600 text-white shadow-md shadow-indigo-500/25'
                        : isDone
                        ? 'text-emerald-400 hover:bg-slate-800/70'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 disabled:opacity-30 disabled:cursor-not-allowed'
                    }`}
                  >
                    <span
                      className={`w-4 h-4 rounded-full text-[10px] font-bold flex items-center justify-center ${
                        isActive
                          ? 'bg-white text-indigo-600'
                          : isDone
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {isDone ? '✓' : step.step}
                    </span>
                    <Icon className="w-3.5 h-3.5 hidden sm:block" />
                    <span className="hidden sm:inline">{step.label}</span>
                  </button>
                );
              })}
            </nav>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 px-4 sm:px-6 py-6 sm:py-8 max-w-7xl mx-auto w-full">
        {activeTab === 'upload' && (
          <UploadSection
            geminiConfigured={geminiConfigured}
            groqConfigured={groqConfigured}
            activeProvider={activeProvider}
            onOpenSettings={() => setSettingsOpen(true)}
            onProcessed={handleProcessed}
          />
        )}

        {activeTab === 'preview' && processData && (
          <PreviewSection
            data={processData}
            annotations={annotations}
            onChangeAnnotations={setAnnotations}
            onGoToExport={() => setActiveTab('export')}
          />
        )}

        {activeTab === 'export' && processData && (
          <ExportSection
            jobId={processData.job_id}
            audioDuration={processData.audio_duration}
            annotations={annotations}
            onBackToPreview={() => setActiveTab('preview')}
          />
        )}
      </main>

      {/* Footer with Optional Demo Drawer */}
      <footer className="border-t border-slate-800/80 bg-slate-950/60 backdrop-blur-md mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-500">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-slate-300">PW Teacher Annotation Studio</span>
            <span>•</span>
            <span>Universal AI Video Pipeline</span>
          </div>

          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={handleLoadOptionalDemo}
              disabled={loadingDemo}
              className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-400 hover:text-indigo-400 transition-colors"
            >
              <Sparkles className="w-3 h-3" />
              {loadingDemo ? 'Loading Demo...' : 'Optional: Load Sample Demo'}
            </button>
            <span className="text-slate-700">|</span>
            <span className="text-[11px] text-slate-500">FastAPI + Whisper + PyAV</span>
          </div>
        </div>
      </footer>

      {/* Settings Modal */}
      <SettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        geminiConfigured={geminiConfigured}
        groqConfigured={groqConfigured}
        activeProvider={activeProvider}
        onSaved={(state) => {
          setGeminiConfigured(state.gemini_configured);
          setGroqConfigured(state.groq_configured);
          setActiveProvider(state.active_provider);
        }}
      />
    </div>
  );
}

export default App;
