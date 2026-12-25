import { X } from "lucide-react";

export type EditorSettings = {
  theme: "system" | "dark" | "light";
  fontSize: number;
  tabSize: number;
  wordWrap: boolean;
  minimap: boolean;
  autosave: boolean;
};

type Props = { value: EditorSettings; onChange: (next: EditorSettings) => void; onClose: () => void };

export default function Settings({ value, onChange, onClose }: Props) {
  const update = (patch: Partial<EditorSettings>) => onChange({ ...value, ...patch });
  return <section className="settings-panel" aria-label="Settings">
    <header><strong>Settings</strong><button title="Close settings" onClick={onClose}><X size={16} /></button></header>
    <label>Color theme<select value={value.theme} onChange={(event) => update({ theme: event.target.value as EditorSettings["theme"] })}><option value="system">System</option><option value="dark">Dark</option><option value="light">Light</option></select></label>
    <label>Font size<input type="number" min={10} max={24} value={value.fontSize} onChange={(event) => update({ fontSize: Math.max(10, Math.min(24, Number(event.target.value) || 13)) })} /></label>
    <label>Tab size<select value={value.tabSize} onChange={(event) => update({ tabSize: Number(event.target.value) })}><option value="2">2 spaces</option><option value="4">4 spaces</option><option value="8">8 spaces</option></select></label>
    <label className="setting-check"><span>Word wrap</span><input type="checkbox" checked={value.wordWrap} onChange={(event) => update({ wordWrap: event.target.checked })} /></label>
    <label className="setting-check"><span>Minimap</span><input type="checkbox" checked={value.minimap} onChange={(event) => update({ minimap: event.target.checked })} /></label>
    <label className="setting-check"><span>Autosave</span><input type="checkbox" checked={value.autosave} onChange={(event) => update({ autosave: event.target.checked })} /></label>
  </section>;
}
