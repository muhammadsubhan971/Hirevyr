import { FileCode2, Files, Settings, Sparkles } from "lucide-react";

type Props = {
  activeView: "explorer" | "task";
  chatOpen: boolean;
  onSelectView: (view: "explorer" | "task") => void;
  onToggleAssistant: () => void;
  onOpenSettings: () => void;
};

export default function ActivityBar({ activeView, chatOpen, onSelectView, onToggleAssistant, onOpenSettings }: Props) {
  return <nav className="activity-bar" aria-label="Views">
    <button className={activeView === "explorer" ? "active" : ""} title="Explorer" onClick={() => onSelectView("explorer")}><Files size={20} /></button>
    <button className={activeView === "task" ? "active" : ""} title="Task brief" onClick={() => onSelectView("task")}><FileCode2 size={20} /></button>
    <button title={chatOpen ? "Hide assistant" : "Show assistant"} onClick={onToggleAssistant}><Sparkles size={19} /></button>
    <button className="activity-bottom" title="Settings" onClick={onOpenSettings}><Settings size={17} /></button>
  </nav>;
}
