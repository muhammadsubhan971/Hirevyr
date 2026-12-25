"use client";

import Editor from "@monaco-editor/react";
import type { FitAddon as FitAddonType } from "@xterm/addon-fit";
import type { Terminal as TerminalType } from "@xterm/xterm";
import {
  Check, ChevronDown, ChevronUp, CircleAlert, CircleCheck, CircleX,
  FileCode2, Files, FolderOpen, LoaderCircle, LockKeyhole, Moon, PanelLeftClose,
  PanelRightClose, Play, RotateCcw, Send, Settings, Sparkles, Sun, X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { ComponentProps, FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ImperativePanelHandle, Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";

const API_URL = "/api";
const API_DISPLAY_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000 (Next.js proxy)";
type ChatMessage = { role: "user" | "assistant"; content: string };
type TestCase = { name?: string; outcome?: string; message?: string; [key: string]: unknown };
type TaskData = { task?: string; brief: string; files: Record<string, string>; readonly_files: Record<string, string> };
type TestResult = { status: string; visible_tests: TestCase[]; hidden: { passed: number; failed: number } };
type MonacoInstance = Parameters<NonNullable<ComponentProps<typeof Editor>["onMount"]>>[0];
const LANGUAGE_BY_EXTENSION: Record<string, { id: string; label: string }> = {
  py: { id: "python", label: "Python" }, js: { id: "javascript", label: "JavaScript" },
  ts: { id: "typescript", label: "TypeScript" }, java: { id: "java", label: "Java" },
  cpp: { id: "cpp", label: "C++" }, go: { id: "go", label: "Go" },
  html: { id: "html", label: "HTML" }, css: { id: "css", label: "CSS" },
  json: { id: "json", label: "JSON" }, md: { id: "markdown", label: "Markdown" },
};

function languageFor(file: string) {
  const extension = file.split(".").pop()?.toLowerCase() || "";
  return LANGUAGE_BY_EXTENSION[extension] || { id: "plaintext", label: "Plain Text" };
}

function isDirty(name: string, current: Record<string, string>, original: Record<string, string>) {
  return current[name] !== undefined && current[name] !== original[name];
}

async function readError(response: Response) {
  if (response.status >= 500) {
    return `The API at ${API_DISPLAY_URL} is not responding correctly. Confirm the backend is running, then retry.`;
  }
  try {
    const payload = await response.json();
    return typeof payload.detail === "string" ? payload.detail : `Request failed (${response.status})`;
  } catch {
    return `Request failed (${response.status})`;
  }
}

function requestError(error: unknown) {
  if (error instanceof TypeError) {
    return `Could not connect to the API at ${API_DISPLAY_URL}. Start the API server, then retry.`;
  }
  return error instanceof Error ? error.message : "The request failed.";
}

export default function Home() {
  const [task, setTask] = useState<TaskData | null>(null);
  const [files, setFiles] = useState<Record<string, string>>({});
  const [activeFile, setActiveFile] = useState("task");
  const [openTabs, setOpenTabs] = useState<string[]>(["task"]);
  const [originalFiles, setOriginalFiles] = useState<Record<string, string>>({});
  const [loadingTask, setLoadingTask] = useState(true);
  const [taskError, setTaskError] = useState("");
  const [running, setRunning] = useState(false);
  const [testResult, setTestResult] = useState<TestResult | null>(null);
  const [testError, setTestError] = useState("");
  const [panelTab, setPanelTab] = useState<"terminal" | "tests">("tests");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");
  const [dark, setDark] = useState(true);
  const [secondsLeft, setSecondsLeft] = useState(42 * 60 + 18);
  const [cursor, setCursor] = useState({ line: 1, column: 1 });
  const [chatOpen, setChatOpen] = useState(true);
  const [activeView, setActiveView] = useState<"explorer" | "task">("explorer");
  const [viewportHeight, setViewportHeight] = useState(800);
  const darkRef = useRef(dark);
  const terminalHost = useRef<HTMLDivElement>(null);
  const terminal = useRef<TerminalType | null>(null);
  const fitAddon = useRef<FitAddonType | null>(null);
  const terminalOutput = useRef<string[]>([]);
  const messagesHost = useRef<HTMLDivElement>(null);
  const editorInstance = useRef<MonacoInstance | null>(null);
  const explorerPanel = useRef<ImperativePanelHandle>(null);
  const assistantPanel = useRef<ImperativePanelHandle>(null);
  const bottomPanel = useRef<ImperativePanelHandle>(null);

  const loadTask = useCallback(async () => {
    setLoadingTask(true);
    setTaskError("");
    try {
      const response = await fetch(`${API_URL}/tasks/rate_limiter`);
      if (!response.ok) throw new Error(await readError(response));
      const data = (await response.json()) as TaskData;
      setTask(data);
      setOriginalFiles(data.files);
      let restored = data.files;
      try {
        const cached = localStorage.getItem(`hirevyr-files-${data.task || "rate_limiter"}`);
        if (cached) restored = { ...data.files, ...JSON.parse(cached) as Record<string, string> };
      } catch {
        localStorage.removeItem("hirevyr-files-rate_limiter");
      }
      setFiles(restored);
      setOpenTabs(["task"]);
      setActiveFile("task");
    } catch (error) {
      setTaskError(requestError(error));
    } finally {
      setLoadingTask(false);
    }
  }, []);

  function writeTerminal(line: string) {
    if (terminal.current) terminal.current.writeln(line);
    else terminalOutput.current.push(line);
  }

  useEffect(() => {
    const saved = localStorage.getItem("hirevyr-theme");
    if (saved === "light" || saved === "dark") setDark(saved === "dark");
    else setDark(window.matchMedia("(prefers-color-scheme: dark)").matches);
    void loadTask();
    const resize = () => setViewportHeight(window.innerHeight);
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, [loadTask]);

  useEffect(() => {
    if (task) localStorage.setItem(`hirevyr-files-${task.task || "rate_limiter"}`, JSON.stringify(files));
  }, [files, task]);

  useEffect(() => {
    const timer = window.setInterval(() => setSecondsLeft((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const runTests = useCallback(async () => {
    setRunning(true);
    setTestError("");
    setTestResult(null);
    setPanelTab("terminal");
    terminal.current?.clear();
    terminalOutput.current = [];
    try {
      const response = await fetch(`${API_URL}/submissions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task: "rate_limiter", files: { "app.py": files["app.py"] || "", "limiter.py": files["limiter.py"] || "" } }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const result = (await response.json()) as TestResult;
      setTestResult(result);
      const cases = result.visible_tests || [];
      if (!cases.length) writeTerminal("No visible test results returned.");
      cases.forEach((test) => writeTerminal(`${test.outcome === "passed" ? "PASS" : "FAIL"} ${test.name || "Visible test"}${test.message ? ` - ${test.message}` : ""}`));
      writeTerminal(`${cases.filter((test) => test.outcome === "passed").length}/${cases.length} visible tests passed.`);
    } catch (error) {
      const message = requestError(error);
      setTestError(message);
      writeTerminal(message);
    } finally {
      setRunning(false);
    }
  }, [files]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key === "Enter") {
        event.preventDefault();
        if (!running && !loadingTask && !taskError) void runTests();
      }
      if (event.ctrlKey && event.key.toLowerCase() === "l") {
        event.preventDefault();
        toggleAssistant();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [loadingTask, runTests, running, taskError]);

  useEffect(() => {
    if (!terminalHost.current) return;
    let cancelled = false;
    let instance: TerminalType | null = null;
    let observer: ResizeObserver | null = null;
    void Promise.all([import("@xterm/xterm"), import("@xterm/addon-fit")]).then(([xterm, addon]) => {
      if (cancelled || !terminalHost.current) return;
      instance = new xterm.Terminal({
        convertEol: true,
        cursorBlink: false,
        disableStdin: true,
        scrollback: 1000,
        fontFamily: "Consolas, 'Cascadia Code', monospace",
        fontSize: 12,
        theme: darkRef.current
          ? { background: "#1e1e1e", foreground: "#cccccc", cursor: "#aeafad", selectionBackground: "#264f78" }
          : { background: "#f7f6f2", foreground: "#1f1f1f", cursor: "#333333", selectionBackground: "#add6ff" },
      });
      const fit = new addon.FitAddon();
      instance.loadAddon(fit);
      instance.open(terminalHost.current);
      terminal.current = instance;
      fitAddon.current = fit;
      terminalOutput.current.forEach((line) => instance?.writeln(line));
      terminalOutput.current = [];
      requestAnimationFrame(() => fit.fit());
      observer = new ResizeObserver(() => fit.fit());
      observer.observe(terminalHost.current);
    });
    return () => {
      cancelled = true;
      observer?.disconnect();
      instance?.dispose();
      terminal.current = null;
      fitAddon.current = null;
    };
  }, []);

  useEffect(() => {
    darkRef.current = dark;
    if (terminal.current) {
      terminal.current.options.theme = dark
        ? { background: "#1e1e1e", foreground: "#cccccc", cursor: "#aeafad", selectionBackground: "#264f78" }
        : { background: "#f7f6f2", foreground: "#1f1f1f", cursor: "#333333", selectionBackground: "#add6ff" };
    }
  }, [dark]);

  useEffect(() => {
    if (panelTab === "terminal") requestAnimationFrame(() => fitAddon.current?.fit());
  }, [panelTab]);

  useEffect(() => {
    if (messagesHost.current) messagesHost.current.scrollTop = messagesHost.current.scrollHeight;
  }, [messages, chatBusy, chatError]);

  const allFiles = useMemo(() => ({ ...files, ...(task?.readonly_files || {}) }), [files, task]);
  const readonly = Boolean(task?.readonly_files?.[activeFile]);

  const requestChat = useCallback(async (conversation: ChatMessage[]) => {
    setChatBusy(true);
    setChatError("");
    try {
      const response = await fetch(`${API_URL}/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: conversation.slice(-20) }) });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      const reply = data.text;
      if (typeof reply !== "string") throw new Error("Chat response did not include a reply");
      setMessages((current) => [...current, { role: "assistant", content: reply }]);
    } catch (error) {
      setChatError(requestError(error));
    } finally {
      setChatBusy(false);
    }
  }, []);

  async function sendMessage(event: FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || chatBusy) return;
    const next = [...messages, { role: "user" as const, content }];
    setMessages(next);
    setDraft("");
    await requestChat(next);
  }

  function toggleTheme() {
    const value = !dark;
    setDark(value);
    localStorage.setItem("hirevyr-theme", value ? "dark" : "light");
  }

  function chooseTheme(value: boolean) {
    setDark(value);
    localStorage.setItem("hirevyr-theme", value ? "dark" : "light");
  }

  function openFile(name: string) {
    setOpenTabs((current) => current.includes(name) ? current : [...current, name]);
    setActiveFile(name);
  }

  function closeTab(name: string) {
    const remaining = openTabs.filter((tab) => tab !== name);
    const next = remaining.length ? remaining : ["task"];
    setOpenTabs(next);
    if (activeFile === name) {
      const index = openTabs.indexOf(name);
      setActiveFile(next[Math.max(0, Math.min(index, next.length - 1))]);
    }
  }

  function resetActiveFile() {
    if (activeFile === "task" || readonly || originalFiles[activeFile] === undefined) return;
    setFiles((current) => ({ ...current, [activeFile]: originalFiles[activeFile] }));
  }

  function insertCode(code: string) {
    if (activeFile !== "task" && !readonly && editorInstance.current) {
      const selection = editorInstance.current.getSelection();
      const range = selection || editorInstance.current.getModel()?.getFullModelRange();
      if (range) {
        editorInstance.current.executeEdits("assistant-insert", [{ range, text: code, forceMoveMarkers: true }]);
        editorInstance.current.focus();
        return;
      }
    }
    const target = Object.keys(files)[0];
    if (!target) return;
    openFile(target);
    setFiles((current) => ({ ...current, [target]: `${current[target] || ""}\n${code}\n` }));
  }

  async function copyCode(code: string) {
    await navigator.clipboard.writeText(code);
  }

  function toggleAssistant() {
    const panel = assistantPanel.current;
    if (!panel) return;
    if (panel.isCollapsed()) panel.expand();
    else panel.collapse();
  }

  const visiblePassed = Boolean(testResult?.visible_tests.length) && testResult!.visible_tests.every((test) => test.outcome === "passed");
  const language = activeFile === "task" ? LANGUAGE_BY_EXTENSION.md : languageFor(activeFile);
  const timerText = `${Math.floor(secondsLeft / 60).toString().padStart(2, "0")}:${(secondsLeft % 60).toString().padStart(2, "0")}`;
  const bottomMin = Math.min(70, (100 / Math.max(1, viewportHeight - 62)) * 100);

  return <div className={`ide ${dark ? "dark" : "light"}`}>
    <header className="titlebar">
      <div className="title-brand"><span className="brand-mark">H</span><strong>HireVyr</strong><span className="title-divider">/</span><span>{task?.task === "rate_limiter" ? "Rate limiter" : "Coding assessment"}</span></div>
      <div className="title-actions"><span className="timer"><i /> {timerText} left</span><div className="theme-toggle" role="group" aria-label="Color theme"><button className={!dark ? "active" : ""} aria-pressed={!dark} onClick={() => chooseTheme(false)}><Sun size={14} /> Light</button><button className={dark ? "active" : ""} aria-pressed={dark} onClick={() => chooseTheme(true)}><Moon size={14} /> Dark</button></div><button className="top-run" disabled={running || loadingTask || Boolean(taskError)} onClick={() => void runTests()}>{running ? <><LoaderCircle size={14} className="spin" /> Running</> : <><Play size={12} fill="currentColor" /> Run</>}</button></div>
    </header>

    <div className="ide-body">
      <nav className="activity-bar" aria-label="Views"><button className={activeView === "explorer" ? "active" : ""} title="Explorer" onClick={() => { setActiveView("explorer"); explorerPanel.current?.expand(); }}><Files size={20} /></button><button className={activeView === "task" ? "active" : ""} title="Task brief" onClick={() => { setActiveView("task"); explorerPanel.current?.expand(); }}><FileCode2 size={20} /></button><button title={chatOpen ? "Hide assistant" : "Show assistant"} onClick={toggleAssistant}><Sparkles size={19} /></button><button className="activity-bottom" title="Switch theme" onClick={toggleTheme}><Settings size={17} /></button></nav>
      <PanelGroup direction="horizontal" className="panel-group" autoSaveId="hirevyr-v3">
        <Panel id="explorer" order={1} ref={explorerPanel} defaultSize={18} minSize={12} maxSize={35} collapsible collapsedSize={0} className="explorer-panel"><aside className="explorer"><div className="side-title">{activeView === "explorer" ? "EXPLORER" : "TASK BRIEF"}<button title="Collapse explorer" onClick={() => explorerPanel.current?.collapse()}><PanelLeftClose size={15} /></button></div>{activeView === "explorer" ? <><div className="folder-title"><FolderOpen size={13} /> RATE_LIMITER</div><button className={`tree-file task-tree ${activeFile === "task" ? "selected" : ""}`} onClick={() => openFile("task")}><FileCode2 size={14} /> Task</button>{loadingTask ? <p className="side-state">Loading files...</p> : taskError ? <div className="side-error">{taskError}<button onClick={() => void loadTask()}>Retry</button></div> : Object.keys(allFiles).map((name) => <button key={name} className={`tree-file ${activeFile === name ? "selected" : ""}`} onClick={() => openFile(name)}><FileCode2 size={14} className="py-file-icon" />{name}{task?.readonly_files?.[name] && <LockKeyhole size={12} className="tiny-lock" />}</button>)}<div className="brief-card"><div className="brief-label">TASK BRIEF</div>{loadingTask ? <p className="side-state">Loading brief...</p> : taskError ? <span>{taskError}</span> : <p>{task?.brief}</p>}</div></> : <div className="brief-page"><div className="brief-label">RATE_LIMITER / BRIEF</div>{loadingTask ? <p className="side-state">Loading brief...</p> : taskError ? <div className="side-error">{taskError}<button onClick={() => void loadTask()}>Retry</button></div> : <p>{task?.brief}</p>}</div>}</aside></Panel>
        <PanelResizeHandle className="resize-handle horizontal-handle" onDoubleClick={() => explorerPanel.current?.resize(18)} />
        <Panel id="center" order={2} defaultSize={56} minSize={30} className="center-panel"><PanelGroup direction="vertical" className="center-group" autoSaveId="hirevyr-v3-center">
          <Panel id="editor" order={1} defaultSize={72} minSize={30} className="editor-panel"><div className="editor-pane"><div className="editor-tabs">{openTabs.map((name) => <button key={name} className={activeFile === name ? "selected" : ""} onClick={() => setActiveFile(name)}>{name === "task" ? <FileCode2 size={14} /> : <FileCode2 size={14} className="py-file-icon" />}<span>{name === "task" ? "Task" : name}</span>{name !== "task" && isDirty(name, files, originalFiles) && <i className="dirty-dot" title="Unsaved changes" />}<span className="tab-close" role="button" aria-label={`Close ${name} tab`} onClick={(event) => { event.stopPropagation(); closeTab(name); }}><X size={13} /></span></button>)}</div><div className="breadcrumb"><span>RATE_LIMITER</span><span className="crumb-separator">/</span><span>{activeFile === "task" ? "Task" : activeFile}</span>{activeFile !== "task" && !readonly && <button title="Reset file to starter" onClick={resetActiveFile}><RotateCcw size={13} /> Reset file</button>}</div><div className={`editor-container ${activeFile === "task" ? "markdown-editor" : ""}`}>{loadingTask ? <div className="load-editor">Loading task...</div> : taskError ? <div className="load-editor">Load the task to start editing.</div> : activeFile === "task" ? <article className="task-markdown"><h1>Task</h1><ReactMarkdown>{task?.brief || ""}</ReactMarkdown></article> : <Editor height="100%" language={language.id} theme={dark ? "vs-dark" : "hirevyr-light"} path={activeFile} value={allFiles[activeFile] || ""} beforeMount={(monaco) => monaco.editor.defineTheme("hirevyr-light", { base: "vs", inherit: true, rules: [], colors: { "editor.background": "#F7F6F2", "editor.foreground": "#1F1F1F", "editorLineNumber.foreground": "#8C8C8C", "editorGutter.background": "#F7F6F2" } })} onMount={(editor) => { editorInstance.current = editor; setCursor({ line: editor.getPosition()?.lineNumber || 1, column: editor.getPosition()?.column || 1 }); editor.onDidChangeCursorPosition((event) => setCursor({ line: event.position.lineNumber, column: event.position.column })); }} onChange={(value) => { if (!readonly) setFiles((current) => ({ ...current, [activeFile]: value || "" })); }} options={{ readOnly: readonly, minimap: { enabled: false }, fontSize: 13, lineNumbers: "on", scrollBeyondLastLine: false, padding: { top: 11 }, automaticLayout: true }} />}</div></div></Panel>
          <PanelResizeHandle className="resize-handle vertical-handle" onDoubleClick={() => bottomPanel.current?.resize(28)} />
          <Panel id="bottom" order={2} ref={bottomPanel} defaultSize={28} minSize={bottomMin} maxSize={70} collapsible collapsedSize={0} className="bottom-panel"><div className="bottom-shell"><div className="bottom-tabs"><button className={panelTab === "terminal" ? "selected" : ""} onClick={() => setPanelTab("terminal")}>TERMINAL</button><button className={panelTab === "tests" ? "selected" : ""} onClick={() => setPanelTab("tests")}>TEST RESULTS</button><button className="panel-close" title="Collapse bottom panel" onClick={() => bottomPanel.current?.collapse()}><ChevronDown size={15} /></button></div><div className="bottom-content"><div className={`terminal-host ${panelTab === "terminal" ? "" : "pane-hidden"}`} ref={terminalHost} /><div className={`test-output ${panelTab === "tests" ? "" : "pane-hidden"}`}>{testError ? <div className="request-error"><CircleAlert size={15} /><span>{testError}</span><button onClick={() => void runTests()}>Retry</button></div> : testResult ? <><div className="test-summary"><span className={visiblePassed ? "ok" : "bad"}>{visiblePassed ? <Check size={14} /> : <CircleAlert size={14} />}{visiblePassed ? "Visible tests passed" : "Visible tests need attention"}</span><span>{testResult.visible_tests.filter((test) => test.outcome === "passed").length}/{testResult.visible_tests.length} passed</span></div>{testResult.visible_tests.map((test, index) => <div className="test-line" key={`${test.name}-${index}`}>{test.outcome === "passed" ? <CircleCheck size={14} className="ok" /> : <CircleX size={14} className="bad" />}<span>{test.name || `Visible test ${index + 1}`}</span><span className="test-detail">{test.message || test.outcome}</span></div>)}</> : <p className="empty-tests">Run tests to see visible test results.</p>}</div></div></div></Panel>
        </PanelGroup></Panel>
        <PanelResizeHandle className="resize-handle horizontal-handle" onDoubleClick={() => assistantPanel.current?.resize(26)} />
        <Panel id="assistant" order={3} ref={assistantPanel} defaultSize={26} minSize={18} maxSize={50} collapsible collapsedSize={0} onCollapse={() => setChatOpen(false)} onExpand={() => setChatOpen(true)} className="assistant-panel"><aside className="assistant"><div className="assistant-heading"><Sparkles size={16} className="assistant-mark" /><div><strong>Assistant</strong><small>Ask about your code</small></div><button title="Collapse assistant" onClick={toggleAssistant}><PanelRightClose size={15} /></button></div><div className="messages" ref={messagesHost}>{messages.length === 0 && <div className="assistant-welcome"><Sparkles size={19} /><h2>How can I help?</h2><p>Talk through the task, your approach, or an edge case. I will help you reason about the code.</p><button onClick={() => setDraft("How should I start?")}>How should I start?</button><button onClick={() => setDraft("What edge cases should I consider?")}>Suggest edge cases</button></div>}{messages.map((message, index) => <div key={index} className={`chat-message ${message.role}`}>{message.role === "assistant" && <Sparkles size={14} className="small-assistant-mark" />}<div className="bubble"><ReactMarkdown components={{ code({ children, className }) { const code = String(children).replace(/\n$/, ""); const block = Boolean(className) || code.includes("\n"); if (!block) return <code className="inline-code">{children}</code>; return <div className="chat-code"><div className="chat-code-tools"><span>{className?.replace("language-", "") || "Code"}</span><button onClick={() => void copyCode(code)}>Copy</button><button onClick={() => insertCode(code)}>Insert</button></div><pre><code>{code}</code></pre></div>; } }}>{message.content}</ReactMarkdown></div></div>)}{chatBusy && <div className="chat-message assistant"><Sparkles size={14} className="small-assistant-mark" /><div className="bubble typing">Thinking...</div></div>}{chatError && <div className="request-error chat-error"><CircleAlert size={14} /><span>{chatError}</span><button onClick={() => void requestChat(messages)}>Retry</button></div>}</div><form className="composer" onSubmit={sendMessage}><textarea value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Ask about your code..." rows={3} disabled={chatBusy} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><div className="composer-actions"><span>@{activeFile === "task" ? "task" : activeFile}</span><span className="composer-hint">Enter to send</span><button type="submit" aria-label="Send" disabled={!draft.trim() || chatBusy}><Send size={14} /></button></div></form></aside></Panel>
      </PanelGroup>
    </div>

    <footer className="statusbar"><span><i /> Sandbox ready</span><span className="status-spacer" /><span>{language.label}</span>{activeFile !== "task" && <span>Ln {cursor.line}, Col {cursor.column}</span>}<span>UTF-8</span><button onClick={toggleAssistant}>{chatOpen ? "Assistant: On" : "Assistant: Off"} <kbd>Ctrl L</kbd></button><button className="status-expand" title="Expand bottom panel" onClick={() => bottomPanel.current?.expand()}><ChevronUp size={13} /></button></footer>
  </div>;
}
