import Editor from "@monaco-editor/react";
import { ComponentProps, MutableRefObject } from "react";
import ReactMarkdown from "react-markdown";
import { FileCode2, RotateCcw, X } from "lucide-react";
import { LANGUAGE_BY_EXTENSION, languageFor, TaskData } from "./types";
import type { EditorSettings } from "./Settings";

export type MonacoInstance = Parameters<NonNullable<ComponentProps<typeof Editor>["onMount"]>>[0];

type Props = {
  activeFile: string;
  openTabs: string[];
  allFiles: Record<string, string>;
  dark: boolean;
  settings: EditorSettings;
  task: TaskData | null;
  loading: boolean;
  error: string;
  editorRef: MutableRefObject<MonacoInstance | null>;
  onSelect: (name: string) => void;
  onClose: (name: string) => void;
  onReset: () => void;
  onChange: (name: string, value: string) => void;
  onCursor: (position: { line: number; column: number }) => void;
  isDirty: (name: string) => boolean;
};

export default function EditorArea({ activeFile, openTabs, allFiles, dark, settings, task, loading, error, editorRef, onSelect, onClose, onReset, onChange, onCursor, isDirty }: Props) {
  const readonly = activeFile === "store.py";
  const language = activeFile === "task" ? LANGUAGE_BY_EXTENSION.md : languageFor(activeFile);

  return <div className="editor-pane">
    <div className="editor-tabs">{openTabs.map((name) => <button key={name} className={activeFile === name ? "selected" : ""} onClick={() => onSelect(name)}>{name === "task" ? <FileCode2 size={14} /> : <FileCode2 size={14} className="py-file-icon" />}<span>{name === "task" ? "Task" : name}</span>{name !== "task" && isDirty(name) && <i className="dirty-dot" title="Unsaved changes" />}<span className="tab-close" role="button" aria-label={`Close ${name} tab`} onClick={(event) => { event.stopPropagation(); onClose(name); }}><X size={13} /></span></button>)}</div>
    <div className="breadcrumb"><span>RATE_LIMITER</span><span className="crumb-separator">/</span><span>{activeFile === "task" ? "Task" : activeFile}</span>{activeFile !== "task" && !readonly && <button title="Reset file to starter" onClick={onReset}><RotateCcw size={13} /> Reset file</button>}</div>
    <div className={`editor-container ${activeFile === "task" ? "markdown-editor" : ""}`}>
      {loading ? <div className="load-editor">Loading task...</div> : error ? <div className="load-editor">Load the task to start editing.</div> : activeFile === "task" ? <article className="task-markdown"><h1>Task</h1><ReactMarkdown>{task?.brief || ""}</ReactMarkdown></article> : <Editor key={activeFile} height="100%" language={language.id} theme={dark ? "vs-dark" : "hirevyr-light"} path={activeFile} value={allFiles[activeFile] ?? ""} beforeMount={(monaco) => monaco.editor.defineTheme("hirevyr-light", { base: "vs", inherit: true, rules: [], colors: { "editor.background": "#F7F6F2", "editor.foreground": "#1F1F1F", "editorLineNumber.foreground": "#8C8C8C", "editorGutter.background": "#F7F6F2" } })} onMount={(editor) => { editorRef.current = editor; onCursor({ line: editor.getPosition()?.lineNumber || 1, column: editor.getPosition()?.column || 1 }); editor.onDidChangeCursorPosition((event) => onCursor({ line: event.position.lineNumber, column: event.position.column })); }} onChange={(value) => { if (!readonly) onChange(activeFile, value || ""); }} options={{ readOnly: readonly, minimap: { enabled: settings.minimap }, fontSize: settings.fontSize, tabSize: settings.tabSize, insertSpaces: true, wordWrap: settings.wordWrap ? "on" : "off", lineNumbers: "on", scrollBeyondLastLine: false, padding: { top: 11 }, automaticLayout: true }} />}
    </div>
  </div>;
}
