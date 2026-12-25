import { LoaderCircle, Play, Settings2 } from "lucide-react";

type Props = {
  taskName: string;
  timerText: string;
  running: boolean;
  disabled: boolean;
  onOpenSettings: () => void;
  onRun: () => void;
};

export default function TitleBar({ taskName, timerText, running, disabled, onOpenSettings, onRun }: Props) {
  return <header className="titlebar">
    <div className="title-brand"><span className="brand-mark">H</span><strong>HireVyr</strong><span className="title-divider">/</span><span>{taskName}</span></div>
    <div className="title-actions"><span className="timer"><i /> {timerText} left</span><button className="settings-trigger" title="Settings" onClick={onOpenSettings}><Settings2 size={16} /></button><button className="top-run" disabled={disabled} onClick={onRun}>{running ? <><LoaderCircle size={14} className="spin" /> Running</> : <><Play size={12} fill="currentColor" /> Run</>}</button></div>
  </header>;
}
