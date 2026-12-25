"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronUp } from "lucide-react";
import { ImperativePanelHandle, Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import ActivityBar from "./components/ActivityBar";
import Assistant from "./components/Assistant";
import BottomPanel from "./components/BottomPanel";
import EditorArea, { MonacoInstance } from "./components/EditorArea";
import Explorer from "./components/Explorer";
import TitleBar from "./components/TitleBar";
import Settings, { EditorSettings } from "./components/Settings";
import { languageFor } from "./components/types";
import { useChat } from "./hooks/useChat";
import { useTaskWorkspace } from "./hooks/useTaskWorkspace";
import { useTerminal } from "./hooks/useTerminal";
import { getSessionId, recordEvent } from "./hooks/eventLog";

const DEFAULT_SETTINGS: EditorSettings = { theme: "system", fontSize: 13, tabSize: 4, wordWrap: false, minimap: false, autosave: true };

export default function Home() {
  const [settings, setSettings] = useState<EditorSettings>(DEFAULT_SETTINGS);
  const [settingsReady, setSettingsReady] = useState(false);
  const workspace = useTaskWorkspace(settings.autosave, settingsReady);
  const chat = useChat(workspace.task?.task || "rate_limiter", { ...workspace.files, ...(workspace.task?.readonly_files || {}) });
  const [dark, setDark] = useState(true);
  const [secondsLeft, setSecondsLeft] = useState(42 * 60 + 18);
  const [cursor, setCursor] = useState({ line: 1, column: 1 });
  const [chatOpen, setChatOpen] = useState(true);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activeView, setActiveView] = useState<"explorer" | "task">("explorer");
  const [panelTab, setPanelTab] = useState<"terminal" | "tests">("tests");
  const [viewportHeight, setViewportHeight] = useState(800);
  const [running, setRunning] = useState(false);
  const [testResult, setTestResult] = useState<import("./components/types").TestResult | null>(null);
  const [testError, setTestError] = useState("");
  const editorRef = useRef<MonacoInstance | null>(null);
  const explorerPanel = useRef<ImperativePanelHandle>(null);
  const assistantPanel = useRef<ImperativePanelHandle>(null);
  const bottomPanel = useRef<ImperativePanelHandle>(null);
  const terminal = useTerminal(dark, panelTab === "terminal");
  const previousFiles = useRef<Record<string, string> | null>(null);

  useEffect(() => {
    const before = previousFiles.current;
    previousFiles.current = workspace.files;
    if (!before) return;
    const timers = Object.keys(workspace.files).flatMap((file) => {
      const snapshot = workspace.files[file];
      if (before[file] === undefined || before[file] === snapshot) return [];
      return [window.setTimeout(() => recordEvent("code_edit", file, snapshot), 3000)];
    });
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [workspace.files]);

  useEffect(() => {
    try {
      const stored = localStorage.getItem("hirevyr-settings");
      if (stored) setSettings({ ...DEFAULT_SETTINGS, ...JSON.parse(stored) as Partial<EditorSettings> });
      else {
        const oldTheme = localStorage.getItem("hirevyr-theme");
        if (oldTheme === "dark" || oldTheme === "light") setSettings({ ...DEFAULT_SETTINGS, theme: oldTheme });
      }
    } catch { setSettings(DEFAULT_SETTINGS); }
    setSettingsReady(true);
    const resize = () => setViewportHeight(window.innerHeight);
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);

  useEffect(() => {
    if (!settingsReady) return;
    localStorage.setItem("hirevyr-settings", JSON.stringify(settings));
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setDark(settings.theme === "system" ? media.matches : settings.theme === "dark");
    update();
    if (settings.theme === "system") {
      media.addEventListener("change", update);
      return () => media.removeEventListener("change", update);
    }
  }, [settings, settingsReady]);

  useEffect(() => {
    const timer = window.setInterval(() => setSecondsLeft((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, []);

  async function runTests() {
    setRunning(true);
    setTestError("");
    setTestResult(null);
    setPanelTab("terminal");
    terminal.clear();
    try {
      const response = await fetch("/api/submissions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: getSessionId(), task: "rate_limiter", files: workspace.files }),
      });
      if (!response.ok) {
        let detail = `Request failed (${response.status})`;
        try {
          const body = await response.json();
          if (typeof body.detail === "string") detail = body.detail;
        } catch {}
        throw new Error(detail);
      }
      const result = await response.json() as import("./components/types").TestResult;
      setTestResult(result);
      if (result.error_detail) {
        const detail = result.error_detail;
        terminal.write(`${detail.type} in ${detail.file}:${detail.line}`);
        return;
      }
      const cases = result.visible_tests || [];
      if (!cases.length) terminal.write("No visible test results returned.");
      cases.forEach((test) => terminal.write(`${test.outcome === "passed" ? "PASS" : "FAIL"} ${test.name || "Visible test"}${test.message ? ` - ${test.message}` : ""}`));
      terminal.write(`${cases.filter((test) => test.outcome === "passed").length}/${cases.length} visible tests passed.`);
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not run tests.";
      setTestError(message);
      terminal.write(message);
    } finally {
      setRunning(false);
    }
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key === "Enter") {
        event.preventDefault();
        if (!running && !workspace.loadingTask && !workspace.taskError) void runTests();
      }
      if (event.ctrlKey && event.key.toLowerCase() === "l") {
        event.preventDefault();
        toggleAssistant();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [running, workspace.loadingTask, workspace.taskError, workspace.files]);

  function toggleAssistant() {
    const panel = assistantPanel.current;
    if (!panel) return;
    if (panel.isCollapsed()) panel.expand();
    else panel.collapse();
  }

  function insertCode(code: string, targetFile?: string) {
    if (targetFile && workspace.files[targetFile] !== undefined) {
      workspace.openFile(targetFile);
      workspace.updateFile(targetFile, code);
      recordEvent("code_insert", targetFile, code);
      return;
    }
    if (workspace.activeFile !== "task" && !workspace.readonly && editorRef.current) {
      const range = editorRef.current.getSelection() || editorRef.current.getModel()?.getFullModelRange();
      if (range) {
        editorRef.current.executeEdits("assistant-insert", [{ range, text: code, forceMoveMarkers: true }]);
        editorRef.current.focus();
        recordEvent("code_insert", workspace.activeFile, code);
        return;
      }
    }
    const target = workspace.files["limiter.py"] !== undefined ? "limiter.py" : Object.keys(workspace.files)[0];
    if (!target) return;
    workspace.openFile(target);
    workspace.updateFile(target, `${workspace.files[target] || ""}\n${code}\n`);
    recordEvent("code_insert", target, code);
  }

  async function copyCode(code: string) {
    await navigator.clipboard.writeText(code);
  }

  const language = workspace.activeFile === "task" ? { id: "markdown", label: "Markdown" } : languageFor(workspace.activeFile);
  const timerText = `${Math.floor(secondsLeft / 60).toString().padStart(2, "0")}:${(secondsLeft % 60).toString().padStart(2, "0")}`;
  const bottomMin = Math.min(70, (100 / Math.max(1, viewportHeight - 62)) * 100);

  return <div className={`ide ${dark ? "dark" : "light"}`}>
    <TitleBar taskName={workspace.task?.task === "rate_limiter" ? "Rate limiter" : "Coding assessment"} timerText={timerText} running={running} disabled={running || workspace.loadingTask || Boolean(workspace.taskError)} onOpenSettings={() => setSettingsOpen((open) => !open)} onRun={() => void runTests()} />
    <div className="ide-body">
      <ActivityBar activeView={activeView} chatOpen={chatOpen} onSelectView={(view) => { setActiveView(view); explorerPanel.current?.expand(); }} onToggleAssistant={toggleAssistant} onOpenSettings={() => setSettingsOpen((open) => !open)} />
      <PanelGroup direction="horizontal" className="panel-group" autoSaveId="hirevyr-v3">
        <Panel id="explorer" order={1} ref={explorerPanel} defaultSize={18} minSize={12} maxSize={35} collapsible collapsedSize={0} className="explorer-panel"><Explorer activeView={activeView} activeFile={workspace.activeFile} allFiles={workspace.allFiles} task={workspace.task} loading={workspace.loadingTask} error={workspace.taskError} onOpenFile={workspace.openFile} onCollapse={() => explorerPanel.current?.collapse()} onRetry={() => void workspace.loadTask()} onCreateFile={workspace.createFile} onRenameFile={workspace.renameFile} onDeleteFile={workspace.deleteFile} /></Panel>
        <PanelResizeHandle className="resize-handle horizontal-handle" onDoubleClick={() => explorerPanel.current?.resize(18)} />
        <Panel id="center" order={2} defaultSize={56} minSize={30} className="center-panel"><PanelGroup direction="vertical" className="center-group" autoSaveId="hirevyr-v3-center">
          <Panel id="editor" order={1} defaultSize={72} minSize={30} className="editor-panel"><EditorArea activeFile={workspace.activeFile} openTabs={workspace.openTabs} allFiles={workspace.allFiles} dark={dark} settings={settings} task={workspace.task} loading={workspace.loadingTask} error={workspace.taskError} editorRef={editorRef} onSelect={workspace.setActiveFile} onClose={workspace.closeTab} onReset={workspace.resetFile} onChange={workspace.updateFile} onCursor={setCursor} isDirty={workspace.isDirty} /></Panel>
          <PanelResizeHandle className="resize-handle vertical-handle" onDoubleClick={() => bottomPanel.current?.resize(28)} />
          <Panel id="bottom" order={2} ref={bottomPanel} defaultSize={28} minSize={bottomMin} maxSize={70} collapsible collapsedSize={0} className="bottom-panel"><BottomPanel panelRef={bottomPanel} panelTab={panelTab} onPanelTab={setPanelTab} terminalHost={terminal.host} testError={testError} testResult={testResult} onRun={() => void runTests()} /></Panel>
        </PanelGroup></Panel>
        <PanelResizeHandle className="resize-handle horizontal-handle" onDoubleClick={() => assistantPanel.current?.resize(26)} />
        <Panel id="assistant" order={3} ref={assistantPanel} defaultSize={26} minSize={18} maxSize={50} collapsible collapsedSize={0} onCollapse={() => setChatOpen(false)} onExpand={() => setChatOpen(true)} className="assistant-panel"><Assistant messages={chat.messages} draft={chat.draft} busy={chat.busy} error={chat.error} activeFile={workspace.activeFile} messagesHost={chat.messagesHost} onDraft={chat.setDraft} onSend={chat.send} onRetry={chat.retry} onToggle={toggleAssistant} onCopy={copyCode} onInsert={insertCode} /></Panel>
      </PanelGroup>
    </div>
    <footer className="statusbar"><span><i /> Sandbox ready</span><span className="status-spacer" /><span>{language.label}</span>{workspace.activeFile !== "task" && <span>Ln {cursor.line}, Col {cursor.column}</span>}<span>UTF-8</span><button onClick={toggleAssistant}>{chatOpen ? "Assistant: On" : "Assistant: Off"} <kbd>Ctrl L</kbd></button><button className="status-expand" title="Expand bottom panel" onClick={() => bottomPanel.current?.expand()}><ChevronUp size={13} /></button></footer>
    {settingsOpen && <Settings value={settings} onChange={setSettings} onClose={() => setSettingsOpen(false)} />}
  </div>;
}
