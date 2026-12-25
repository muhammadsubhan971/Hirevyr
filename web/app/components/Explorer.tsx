import { useState } from "react";
import { FileCode2, FilePlus2, FolderOpen, LockKeyhole, MoreHorizontal, PanelLeftClose, Pencil, Trash2 } from "lucide-react";
import type { TaskData } from "./types";

type Props = {
  activeView: "explorer" | "task";
  activeFile: string;
  allFiles: Record<string, string>;
  task: TaskData | null;
  loading: boolean;
  error: string;
  onOpenFile: (name: string) => void;
  onCollapse: () => void;
  onRetry: () => void;
  onCreateFile: (name: string) => boolean;
  onRenameFile: (oldName: string, newName: string) => boolean;
  onDeleteFile: (name: string) => boolean;
};

const TASK_FILES = new Set(["app.py", "limiter.py", "store.py"]);

export default function Explorer({ activeView, activeFile, allFiles, task, loading, error, onOpenFile, onCollapse, onRetry, onCreateFile, onRenameFile, onDeleteFile }: Props) {
  const [menu, setMenu] = useState<{ x: number; y: number; file?: string }>({ x: 0, y: 0 });
  const userFile = (name: string) => !TASK_FILES.has(name) && !task?.readonly_files?.[name];

  function create() {
    const name = window.prompt("New Python file name", "new_file.py")?.trim();
    if (name && !onCreateFile(name)) window.alert("Use a unique Python filename (up to 10 user files). Reserved and test files are not allowed.");
    setMenu({ x: 0, y: 0 });
  }

  function rename(name: string) {
    const nextName = window.prompt("Rename Python file", name)?.trim();
    if (nextName && !onRenameFile(name, nextName)) window.alert("That filename is invalid or already in use.");
    setMenu({ x: 0, y: 0 });
  }

  function remove(name: string) {
    if (window.confirm(`Delete ${name}?`)) onDeleteFile(name);
    setMenu({ x: 0, y: 0 });
  }

  return <aside className="explorer" onContextMenu={(event) => { event.preventDefault(); setMenu({ x: event.clientX, y: event.clientY, file: event.target instanceof HTMLElement ? event.target.closest<HTMLElement>("[data-file]")?.dataset.file : undefined }); }} onClick={() => menu.x && setMenu({ x: 0, y: 0 })}>
    <div className="side-title">{activeView === "explorer" ? "EXPLORER" : "TASK BRIEF"}<button title="Collapse explorer" onClick={onCollapse}><PanelLeftClose size={15} /></button></div>
    {activeView === "explorer" ? <>
      <div className="folder-title"><FolderOpen size={13} /> RATE_LIMITER <button title="New Python file" onClick={create}><FilePlus2 size={14} /></button><button title="Explorer actions" onClick={(event) => { event.stopPropagation(); setMenu({ x: event.currentTarget.getBoundingClientRect().left, y: event.currentTarget.getBoundingClientRect().bottom }); }}><MoreHorizontal size={15} /></button></div>
      <button className={`tree-file task-tree ${activeFile === "task" ? "selected" : ""}`} onClick={() => onOpenFile("task")}><FileCode2 size={14} /> Task</button>
      {loading ? <p className="side-state">Loading files...</p> : error ? <div className="side-error">{error}<button onClick={onRetry}>Retry</button></div> : Object.keys(allFiles).map((name) => <div key={name} data-file={name} className={`tree-row ${activeFile === name ? "selected" : ""}`}>
        <button className={`tree-file ${activeFile === name ? "selected" : ""}`} onClick={() => onOpenFile(name)}><FileCode2 size={14} className="py-file-icon" />{name}{task?.readonly_files?.[name] && <LockKeyhole size={12} className="tiny-lock" />}</button>
        {userFile(name) && <span className="tree-actions"><button title={`Rename ${name}`} onClick={() => rename(name)}><Pencil size={12} /></button><button title={`Delete ${name}`} onClick={() => remove(name)}><Trash2 size={12} /></button></span>}
      </div>)}
      <div className="brief-card"><div className="brief-label">TASK BRIEF</div>{loading ? <p className="side-state">Loading brief...</p> : error ? <span>{error}</span> : <p>{task?.brief}</p>}</div>
    </> : <div className="brief-page"><div className="brief-label">RATE_LIMITER / BRIEF</div>{loading ? <p className="side-state">Loading brief...</p> : error ? <div className="side-error">{error}<button onClick={onRetry}>Retry</button></div> : <p>{task?.brief}</p>}</div>}
    {menu.x !== 0 && <div className="explorer-context" style={{ left: menu.x, top: menu.y }} onClick={(event) => event.stopPropagation()}>
      <button onClick={create}><FilePlus2 size={13} /> New Python file</button>
      {menu.file && userFile(menu.file) && <><button onClick={() => rename(menu.file!)}><Pencil size={13} /> Rename</button><button onClick={() => remove(menu.file!)}><Trash2 size={13} /> Delete</button></>}
    </div>}
  </aside>;
}
