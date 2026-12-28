"use client";

import { useEffect, useState } from "react";
import { Check, Download, Eye, EyeOff, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { SegmentedTabs } from "@/components/ui/segmented-tabs";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Textarea } from "@/components/ui/textarea";
import { SecuritySettingsPanel } from "./SecuritySettingsPanel";
import { AccessSettings } from "@/components/settings/AccessSettings";
import type { LLMConfig, LLMProvider } from "@/hooks/useModelConfig";
import { getSecurityStatus, type SecurityStatus } from "@/lib/securityApi";
import type { WorkspaceExportFormat, WorkspaceItem } from "@/lib/workspaceApi";
import { SHORTCUT_CATALOG } from "@/lib/shortcuts";
import { StudyBuddyPanel } from "./StudyBuddyPanel";
import { WeeklyChallengesPanel } from "./WeeklyChallengesPanel";
import {
  DEFAULT_PREFERENCES,
  STUDY_HOURS_MAX,
  STUDY_HOURS_MIN,
  type ReadingFontSize,
  type Theme,
  type TutorStyle,
  type UserPreferences,
  type UserPreferencesUpdate,
} from "@/lib/preferencesApi";

export interface SettingsPageProps {
  config: LLMConfig;
  onSaveConfig: (updates: Partial<LLMConfig>) => void;
  onResetDefaults: () => void;
  currentWorkspace?: WorkspaceItem | null;
  onNavigateBack: () => void;
  /** Persisted learner preferences (LSI-044); defaults applied when absent. */
  preferences?: UserPreferences | null;
  /** Persist a preference patch; absent means preferences are read-only here. */
  onSavePreferences?: (patch: UserPreferencesUpdate) => Promise<void> | void;
  /** Download the caller-owned, versioned workspace archive (LSI-045). */
  onExportWorkspace?: () => Promise<void>;
  /** Download a workspace export format (Markdown/PDF/Anki/Mermaid, BD-120). */
  onExportWorkspaceFormat?: (format: WorkspaceExportFormat) => Promise<void>;
}

const exportFormatOptions: Array<{ value: WorkspaceExportFormat; label: string }> = [
  { value: "markdown", label: "Markdown outline (Obsidian)" },
  { value: "pdf", label: "PDF study guide" },
  { value: "apkg", label: "Anki flashcards (.apkg)" },
  { value: "mermaid", label: "Mermaid diagram" },
];

const models: Record<LLMProvider, string[]> = {
  gemini: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  openai: ["gpt-4o", "gpt-4o-mini", "o3-mini"],
  anthropic: ["claude-3-7-sonnet", "claude-3-5-sonnet", "claude-3-5-haiku"],
  deepseek: ["deepseek-reasoner", "deepseek-chat"],
  ollama: ["deepseek-r1", "llama3.3", "qwen2.5-coder", "mistral"],
  mock: ["mock-stream"],
};

const providerLabels: Record<LLMProvider, string> = {
  gemini: "Google Gemini", openai: "OpenAI", anthropic: "Anthropic Claude",
  deepseek: "DeepSeek", ollama: "Ollama", mock: "Mock Engine",
};

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return <section className="space-y-1"><h2 className="text-sm font-medium text-foreground">{title}</h2><p className="text-sm text-foreground-muted">{description}</p><div className="mt-4 border-y border-border">{children}</div></section>;
}

function Row({ label, description, children, disabled = false }: { label: string; description: string; children: React.ReactNode; disabled?: boolean }) {
  return <div className={"flex flex-col gap-3 border-b border-border px-0 py-4 last:border-b-0 sm:grid sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-6 " + (disabled ? "opacity-50" : "")}><div className="min-w-0"><p className="text-sm font-medium text-foreground">{label}</p><p className="mt-1 text-sm text-foreground-muted">{description}</p></div><div className="min-w-0 shrink-0">{children}</div></div>;
}

export function SettingsPage({ config, onSaveConfig, onResetDefaults, currentWorkspace, onNavigateBack, preferences, onSavePreferences, onExportWorkspace, onExportWorkspaceFormat }: SettingsPageProps) {
  const storedPrefs = preferences ?? DEFAULT_PREFERENCES;
  const [provider, setProvider] = useState<LLMProvider>(config.provider);
  const [model, setModel] = useState(config.model);
  const [temperature, setTemperature] = useState(config.temperature);
  const [maxTokens, setMaxTokens] = useState(config.maxTokens);
  const [systemPrompt, setSystemPrompt] = useState(config.systemPrompt);
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState(config.ollamaBaseUrl);
  const [keys, setKeys] = useState({ gemini: config.geminiApiKey, openai: config.openaiApiKey, anthropic: config.anthropicApiKey, deepseek: config.deepseekApiKey });
  const [showKey, setShowKey] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resetOpen, setResetOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportFormat, setExportFormat] = useState<WorkspaceExportFormat>("markdown");
  const [isExportingFormat, setIsExportingFormat] = useState(false);
  const [formatExportError, setFormatExportError] = useState<string | null>(null);
  const [theme, setTheme] = useState<Theme>(storedPrefs.theme);
  const [readingFontSize, setReadingFontSize] = useState<ReadingFontSize>(storedPrefs.readingFontSize);
  const [reducedMotion, setReducedMotion] = useState(storedPrefs.reducedMotion);
  const [defaultStudyHours, setDefaultStudyHours] = useState(storedPrefs.defaultStudyHours);
  const [tutorStyle, setTutorStyle] = useState<TutorStyle>(storedPrefs.tutorStyle);
  const [securityStatus, setSecurityStatus] = useState<SecurityStatus | null>(null);

  useEffect(() => {
    const workspaceId = currentWorkspace?.id;
    if (!workspaceId) {
      setSecurityStatus(null);
      return;
    }
    const controller = new AbortController();
    let cancelled = false;
    getSecurityStatus(workspaceId, controller.signal)
      .then((status) => { if (!cancelled) setSecurityStatus(status); })
      .catch(() => { if (!cancelled) setSecurityStatus(null); });
    return () => { cancelled = true; controller.abort(); };
  }, [currentWorkspace?.id]);

  useEffect(() => { setProvider(config.provider); setModel(config.model); setTemperature(config.temperature); setMaxTokens(config.maxTokens); setSystemPrompt(config.systemPrompt); setOllamaBaseUrl(config.ollamaBaseUrl); setKeys({ gemini: config.geminiApiKey, openai: config.openaiApiKey, anthropic: config.anthropicApiKey, deepseek: config.deepseekApiKey }); }, [config]);
  useEffect(() => { setTheme(storedPrefs.theme); setReadingFontSize(storedPrefs.readingFontSize); setReducedMotion(storedPrefs.reducedMotion); setDefaultStudyHours(storedPrefs.defaultStudyHours); setTutorStyle(storedPrefs.tutorStyle); }, [storedPrefs]);
  const modelChanged = provider !== config.provider || model !== config.model || temperature !== config.temperature || maxTokens !== config.maxTokens || systemPrompt !== config.systemPrompt || ollamaBaseUrl !== config.ollamaBaseUrl || keys.gemini !== config.geminiApiKey || keys.openai !== config.openaiApiKey || keys.anthropic !== config.anthropicApiKey || keys.deepseek !== config.deepseekApiKey;
  const preferencesChanged = theme !== storedPrefs.theme || readingFontSize !== storedPrefs.readingFontSize || reducedMotion !== storedPrefs.reducedMotion || defaultStudyHours !== storedPrefs.defaultStudyHours || tutorStyle !== storedPrefs.tutorStyle;
  const hasChanges = modelChanged || preferencesChanged;

  const selectProvider = (next: LLMProvider) => { setProvider(next); setModel(models[next][0]); };
  const save = () => {
    setError(null);
    if (provider === "ollama") { try { new URL(ollamaBaseUrl); } catch { setError("Invalid Ollama Server URL. Please enter a valid http:// or https:// URL."); return; } }
    if (defaultStudyHours < STUDY_HOURS_MIN || defaultStudyHours > STUDY_HOURS_MAX) { setError(`Weekly study time must be between ${STUDY_HOURS_MIN} and ${STUDY_HOURS_MAX} hours.`); return; }
    onSaveConfig({ provider, model, temperature, maxTokens, systemPrompt, ollamaBaseUrl: ollamaBaseUrl.trim(), geminiApiKey: keys.gemini.trim(), openaiApiKey: keys.openai.trim(), anthropicApiKey: keys.anthropic.trim(), deepseekApiKey: keys.deepseek.trim() });
    if (onSavePreferences && preferencesChanged) {
      const patch: UserPreferencesUpdate = {};
      if (theme !== storedPrefs.theme) patch.theme = theme;
      if (readingFontSize !== storedPrefs.readingFontSize) patch.readingFontSize = readingFontSize;
      if (reducedMotion !== storedPrefs.reducedMotion) patch.reducedMotion = reducedMotion;
      if (defaultStudyHours !== storedPrefs.defaultStudyHours) patch.defaultStudyHours = defaultStudyHours;
      if (tutorStyle !== storedPrefs.tutorStyle) patch.tutorStyle = tutorStyle;
      void onSavePreferences(patch);
    }
  };
  const currentKey = provider === "gemini" || provider === "openai" || provider === "anthropic" || provider === "deepseek" ? provider : null;
  const canExport = Boolean(onExportWorkspace) && Boolean(currentWorkspace);
  const exportWorkspaceData = async () => {
    if (!onExportWorkspace) return;
    setExportError(null);
    setIsExporting(true);
    try {
      await onExportWorkspace();
    } catch {
      setExportError("Could not export workspace data. Please try again.");
    } finally {
      setIsExporting(false);
    }
  };
  const canExportFormat = Boolean(onExportWorkspaceFormat) && Boolean(currentWorkspace);
  const exportWorkspaceFormatData = async () => {
    if (!onExportWorkspaceFormat) return;
    setFormatExportError(null);
    setIsExportingFormat(true);
    try {
      await onExportWorkspaceFormat(exportFormat);
    } catch {
      setFormatExportError("Could not export workspace in this format. Please try again.");
    } finally {
      setIsExportingFormat(false);
    }
  };

  return <main className="flex min-h-0 flex-1 flex-col bg-background" aria-label="Settings">
    <Tabs defaultValue="models" orientation="vertical" className="min-h-0 flex-1 p-6 sm:flex-row">
      <TabsList variant="line" className="w-full shrink-0 sm:w-44">
        <TabsTrigger value="models">Models</TabsTrigger><TabsTrigger value="workspaces">Workspaces</TabsTrigger><TabsTrigger value="access">Access</TabsTrigger><TabsTrigger value="general">General</TabsTrigger><TabsTrigger value="study-buddy">Study buddy</TabsTrigger><TabsTrigger value="challenges">Challenges</TabsTrigger>{currentWorkspace && securityStatus?.canManage && <TabsTrigger value="security">Security</TabsTrigger>}<TabsTrigger value="appearance">Appearance</TabsTrigger><TabsTrigger value="shortcuts">Shortcuts</TabsTrigger><TabsTrigger value="about">About</TabsTrigger>
      </TabsList>
      <div className="min-w-0 flex-1 overflow-y-auto sm:ps-8">
        <TabsContent value="models"><div className="max-w-2xl space-y-8"><Section title="Models" description="Choose the provider and model used for new responses."><Row label="Provider" description="The model service used by GraphMind."><Select value={provider} onValueChange={(value) => selectProvider(value as LLMProvider)}><SelectTrigger aria-label="Provider"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(providerLabels).map(([id, label]) => <SelectItem key={id} value={id}>{label}</SelectItem>)}</SelectContent></Select></Row><Row label="Model" description="The model identifier sent to the selected provider."><Select value={model} onValueChange={(value) => setModel(value as string)}><SelectTrigger aria-label="Model"><SelectValue /></SelectTrigger><SelectContent>{models[provider].map((item) => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent></Select></Row>{currentKey && <Row label={providerLabels[currentKey] + " API Key"} description="Stored locally in this browser."><div className="flex gap-2"><Input className="w-72" aria-label={providerLabels[currentKey] + " API Key"} type={showKey ? "text" : "password"} value={keys[currentKey]} onChange={(event) => setKeys({ ...keys, [currentKey]: event.target.value })} /><Button size="icon-sm" variant="ghost" aria-label="Toggle API key visibility" onClick={() => setShowKey(!showKey)}>{showKey ? <EyeOff /> : <Eye />}</Button></div></Row>}{provider === "ollama" && <Row label="Ollama Server URL" description="The local OpenAI-compatible Ollama endpoint."><Input className="w-72" aria-label="Ollama Server URL" value={ollamaBaseUrl} onChange={(event) => setOllamaBaseUrl(event.target.value)} /></Row>}<Row label="Temperature" description="Controls the balance between consistency and variation."><Input className="w-24" aria-label="Temperature" type="number" min="0" max="2" step="0.1" value={temperature} onChange={(event) => setTemperature(Number(event.target.value))} /></Row><Row label="Maximum tokens" description="The response length limit requested from the provider."><Input className="w-28" aria-label="Maximum tokens" type="number" min="1" step="1" value={maxTokens} onChange={(event) => setMaxTokens(Number(event.target.value))} /></Row><Row label="System instructions" description="Additional guidance applied to every response."><Textarea aria-label="System instructions" value={systemPrompt} onChange={(event) => setSystemPrompt(event.target.value)} className="min-h-24 w-80" /></Row></Section></div></TabsContent>
        <TabsContent value="workspaces"><div className="max-w-2xl space-y-8"><Section title="Workspace" description="Storage and current workspace details."><Row label="Current workspace" description={currentWorkspace?.description ?? "Primary workspace for conversation trees."}><span className="text-sm font-medium">{currentWorkspace?.name ?? "Main Workspace"}</span></Row><Row label="Persistence" description="Conversations and nodes are stored in PostgreSQL."><Badge variant="secondary">Connected</Badge></Row></Section><Section title="Data ownership" description="Download the data you own. Exporting and resetting settings never delete your conversations; deleting a workspace does and cannot be undone."><Row label="Export workspace data" description="Download a versioned JSON archive of this workspace's conversations, lessons, and learning material. Provider keys and internal storage are never included."><div className="flex flex-col items-end gap-1"><Button variant="outline" onClick={() => void exportWorkspaceData()} loading={isExporting} loadingLabel="Exporting workspace data" disabled={!canExport}><Download />Export data</Button>{exportError && <span role="alert" className="text-xs text-destructive">{exportError}</span>}</div></Row><Row label="Export study formats" description="Download Obsidian Markdown, a PDF study guide, an Anki flashcard deck, or a Mermaid diagram of this workspace. Credentials and internal storage are never included."><div className="flex flex-col items-end gap-2"><div className="flex flex-wrap items-center justify-end gap-2"><Select value={exportFormat} onValueChange={(value) => setExportFormat(value as WorkspaceExportFormat)} disabled={!canExportFormat || isExportingFormat}><SelectTrigger aria-label="Export format" size="sm"><SelectValue /></SelectTrigger><SelectContent>{exportFormatOptions.map((option) => <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>)}</SelectContent></Select><Button variant="outline" onClick={() => void exportWorkspaceFormatData()} loading={isExportingFormat} loadingLabel="Exporting workspace format" disabled={!canExportFormat}><Download />Download export</Button></div>{formatExportError && <span role="alert" className="text-xs text-destructive">{formatExportError}</span>}</div></Row></Section></div></TabsContent>
        <TabsContent value="access"><div className="max-w-2xl space-y-8"><AccessSettings workspaceId={currentWorkspace?.id} /></div></TabsContent>
        <TabsContent value="general"><Section title="Learning preferences" description="Used as defaults for new roadmaps and tutoring."><Row label="Weekly study time" description="Suggested hours per week for a new roadmap."><div className="flex items-center gap-2"><Input className="w-24" aria-label="Weekly study time" type="number" min={STUDY_HOURS_MIN} max={STUDY_HOURS_MAX} step="0.5" value={defaultStudyHours} onChange={(event) => setDefaultStudyHours(Number(event.target.value))} /><span className="text-sm text-foreground-muted">hours</span></div></Row><Row label="Tutor response style" description="How much detail the tutor includes in explanations."><SegmentedTabs ariaLabel="Tutor response style" size="sm" value={tutorStyle} onChange={(value) => setTutorStyle(value as TutorStyle)} items={[{ id: "concise", label: "Concise" }, { id: "socratic", label: "Socratic" }, { id: "detailed", label: "Detailed" }]} /></Row></Section></TabsContent>
        <TabsContent value="study-buddy"><StudyBuddyPanel workspaceId={currentWorkspace?.id} /></TabsContent>
        <TabsContent value="challenges"><WeeklyChallengesPanel workspaceId={currentWorkspace?.id} /></TabsContent>
        <TabsContent value="appearance"><Section title="Appearance" description="Applies immediately and is saved to your account."><Row label="Theme" description="Choose a theme or follow your device."><Select value={theme} onValueChange={(value) => setTheme(value as Theme)}><SelectTrigger aria-label="Theme"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="system">System</SelectItem><SelectItem value="light">Light</SelectItem><SelectItem value="dark">Dark</SelectItem></SelectContent></Select></Row><Row label="Reading size" description="Scales lesson and message body copy."><SegmentedTabs ariaLabel="Reading size" size="sm" value={readingFontSize} onChange={(value) => setReadingFontSize(value as ReadingFontSize)} items={[{ id: "sm", label: "Small" }, { id: "md", label: "Medium" }, { id: "lg", label: "Large" }]} /></Row><Row label="Reduced motion" description="Shortens transitions and removes nonessential movement."><Switch checked={reducedMotion} onCheckedChange={setReducedMotion} aria-label="Reduced motion" /></Row></Section></TabsContent>
        {currentWorkspace && securityStatus?.canManage && <TabsContent value="security"><SecuritySettingsPanel workspaceId={currentWorkspace.id} /></TabsContent>}
        <TabsContent value="shortcuts"><Section title="Keyboard shortcuts" description="Commands available across the workspace.">{SHORTCUT_CATALOG.map((shortcut) => <Row key={shortcut.id} label={shortcut.label} description={shortcut.description}><kbd className="rounded-md border border-border bg-muted px-2 py-1 font-mono text-xs text-foreground">{shortcut.combo}</kbd></Row>)}</Section></TabsContent>
        <TabsContent value="about"><Section title="About GraphMind" description="Application information."><Row label="Version" description="Graph-first workspace for structured AI conversations."><span className="font-mono text-sm">v0.1.0</span></Row></Section></TabsContent>
      </div>
    </Tabs>
    <footer className="flex items-center justify-between border-t border-border px-6 py-3"><Button variant="ghost" onClick={() => setResetOpen(true)}><RotateCcw />Reset to defaults</Button><div className="flex items-center gap-2">{error && <span role="alert" className="text-sm text-destructive">{error}</span>}{hasChanges && <span className="text-sm text-foreground-muted">Unsaved changes</span>}<Button variant="outline" onClick={onNavigateBack}>Cancel</Button><Button onClick={save}><Check />Save changes</Button></div></footer>
    <ConfirmDialog isOpen={resetOpen} onClose={() => setResetOpen(false)} onConfirm={() => { onResetDefaults(); setResetOpen(false); }} title="Reset local settings" description="Restores this browser's model settings and stored keys to their defaults. It does not delete your account, workspaces, or conversations." confirmText="Reset settings" variant="destructive" />
  </main>;
}
