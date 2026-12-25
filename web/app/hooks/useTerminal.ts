import { useEffect, useRef } from "react";
import type { FitAddon as FitAddonType } from "@xterm/addon-fit";
import type { Terminal as TerminalType } from "@xterm/xterm";

export function useTerminal(dark: boolean, isOpen: boolean) {
  const host = useRef<HTMLDivElement>(null);
  const terminal = useRef<TerminalType | null>(null);
  const fitAddon = useRef<FitAddonType | null>(null);
  const queuedLines = useRef<string[]>([]);
  const darkRef = useRef(dark);

  useEffect(() => {
    darkRef.current = dark;
    if (terminal.current) terminal.current.options.theme = themeFor(dark);
  }, [dark]);

  useEffect(() => {
    if (!host.current) return;
    let cancelled = false;
    let instance: TerminalType | null = null;
    let observer: ResizeObserver | null = null;
    void Promise.all([import("@xterm/xterm"), import("@xterm/addon-fit")]).then(([xterm, addon]) => {
      if (cancelled || !host.current) return;
      instance = new xterm.Terminal({
        convertEol: true,
        cursorBlink: false,
        disableStdin: true,
        scrollback: 1000,
        fontFamily: "Consolas, 'Cascadia Code', monospace",
        fontSize: 12,
        theme: themeFor(darkRef.current),
      });
      const fit = new addon.FitAddon();
      instance.loadAddon(fit);
      instance.open(host.current);
      terminal.current = instance;
      fitAddon.current = fit;
      const initialLines = queuedLines.current.length ? queuedLines.current : ["HireVyr terminal ready. Run tests to see visible results."];
      initialLines.forEach((line) => instance?.writeln(line));
      queuedLines.current = [];
      requestAnimationFrame(() => fit.fit());
      observer = new ResizeObserver(() => fit.fit());
      observer.observe(host.current);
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
    if (isOpen) requestAnimationFrame(() => fitAddon.current?.fit());
  }, [isOpen]);

  function write(line: string) {
    if (terminal.current) terminal.current.writeln(line);
    else queuedLines.current.push(line);
  }

  function clear() {
    if (terminal.current) {
      terminal.current.clear();
      terminal.current.writeln("HireVyr terminal ready. Run tests to see visible results.");
    }
    queuedLines.current = [];
  }

  return { host, write, clear };
}

function themeFor(dark: boolean) {
  return dark
    ? { background: "#1e1e1e", foreground: "#cccccc", cursor: "#aeafad", selectionBackground: "#264f78" }
    : { background: "#f7f6f2", foreground: "#1f1f1f", cursor: "#333333", selectionBackground: "#add6ff" };
}
