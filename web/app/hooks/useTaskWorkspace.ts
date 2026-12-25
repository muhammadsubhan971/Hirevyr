import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { TaskData } from "../components/types";

const API_URL = "/api";
const API_DISPLAY_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000 (Next.js proxy)";
const BLOCKED_FILE_STEMS = new Set(["pytest", "_pytest", "pluggy", "iniconfig", "packaging", "sitecustomize", "usercustomize"]);

async function readError(response: Response) {
  if (response.status >= 500) return `The API at ${API_DISPLAY_URL} is not responding correctly. Confirm the backend is running, then retry.`;
  try {
    const payload = await response.json();
    return typeof payload.detail === "string" ? payload.detail : `Request failed (${response.status})`;
  } catch {
    return `Request failed (${response.status})`;
  }
}

function requestError(error: unknown) {
  if (error instanceof TypeError) return `Could not connect to the API at ${API_DISPLAY_URL}. Start the API server, then retry.`;
  return error instanceof Error ? error.message : "The request failed.";
}

export function useTaskWorkspace(autosave = true, ready = true) {
  const autosaveRef = useRef(autosave);
  autosaveRef.current = autosave;
  const [task, setTask] = useState<TaskData | null>(null);
  const [files, setFiles] = useState<Record<string, string>>({});
  const [activeFile, setActiveFile] = useState("limiter.py");
  const [openTabs, setOpenTabs] = useState<string[]>(["limiter.py", "task"]);
  const [originalFiles, setOriginalFiles] = useState<Record<string, string>>({});
  const [loadingTask, setLoadingTask] = useState(true);
  const [taskError, setTaskError] = useState("");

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
        const cached = autosaveRef.current ? localStorage.getItem(`hirevyr-files-${data.task || "rate_limiter"}`) : null;
        if (cached) restored = { ...data.files, ...JSON.parse(cached) as Record<string, string> };
      } catch {
        localStorage.removeItem("hirevyr-files-rate_limiter");
      }
      setFiles(restored);
      setOpenTabs(["limiter.py", "task"]);
      setActiveFile("limiter.py");
    } catch (error) {
      setTaskError(requestError(error));
    } finally {
      setLoadingTask(false);
    }
  }, []);

  useEffect(() => { if (ready) void loadTask(); }, [loadTask, ready]);
  useEffect(() => {
    if (task && autosave) localStorage.setItem(`hirevyr-files-${task.task || "rate_limiter"}`, JSON.stringify(files));
  }, [autosave, files, task]);

  const allFiles = useMemo(() => ({ ...files, ...(task?.readonly_files || {}) }), [files, task]);
  const readonly = activeFile === "store.py";

  function openFile(name: string) {
    setOpenTabs((current) => current.includes(name) ? current : [...current, name]);
    setActiveFile(name);
  }

  function closeTab(name: string) {
    const remaining = openTabs.filter((tab) => tab !== name);
    const next = remaining.length ? remaining : ["limiter.py", "task"];
    setOpenTabs(next);
    if (activeFile === name) {
      const index = openTabs.indexOf(name);
      setActiveFile(next[Math.min(index, next.length - 1)]);
    }
  }

  function updateFile(name: string, value: string) {
    if (name === "store.py") return;
    setFiles((current) => ({ ...current, [name]: value }));
  }

  function createFile(name: string) {
    if (!/^[a-z_][a-z0-9_]*\.py$/.test(name) || name === "store.py" || name === "conftest.py" || name.startsWith("test_") || BLOCKED_FILE_STEMS.has(name.slice(0, -3))) return false;
    if (Object.keys(files).filter((file) => file !== "app.py" && file !== "limiter.py").length >= 10 && files[name] === undefined) return false;
    if (files[name] !== undefined || task?.readonly_files?.[name] !== undefined) return false;
    setFiles((current) => ({ ...current, [name]: "" }));
    setOpenTabs((current) => current.includes(name) ? current : [...current, name]);
    setActiveFile(name);
    return true;
  }

  function renameFile(oldName: string, newName: string) {
    if (oldName === "app.py" || oldName === "limiter.py" || oldName === "store.py") return false;
    if (!/^[a-z_][a-z0-9_]*\.py$/.test(newName) || newName === "store.py" || newName === "conftest.py" || newName.startsWith("test_") || BLOCKED_FILE_STEMS.has(newName.slice(0, -3))) return false;
    if (files[newName] !== undefined || task?.readonly_files?.[newName] !== undefined || files[oldName] === undefined) return false;
    setFiles((current) => {
      const next = { ...current, [newName]: current[oldName] };
      delete next[oldName];
      return next;
    });
    setOpenTabs((current) => current.map((tab) => tab === oldName ? newName : tab));
    if (activeFile === oldName) setActiveFile(newName);
    return true;
  }

  function deleteFile(name: string) {
    if (name === "app.py" || name === "limiter.py" || name === "store.py" || files[name] === undefined) return false;
    setFiles((current) => {
      const next = { ...current };
      delete next[name];
      return next;
    });
    setOpenTabs((current) => current.filter((tab) => tab !== name));
    if (activeFile === name) setActiveFile("limiter.py");
    return true;
  }

  function isDirty(name: string) {
    return files[name] !== undefined && files[name] !== originalFiles[name];
  }

  function resetFile() {
    if (activeFile === "store.py" || activeFile === "task" || originalFiles[activeFile] === undefined) return;
    setFiles((current) => ({ ...current, [activeFile]: originalFiles[activeFile] }));
  }

  return {
    task, files, allFiles, activeFile, setActiveFile, openTabs, originalFiles,
    loadingTask, taskError, readonly, loadTask, openFile, closeTab, updateFile,
    isDirty, resetFile, createFile, renameFile, deleteFile,
  };
}
