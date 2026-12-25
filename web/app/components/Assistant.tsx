import { FormEvent, MutableRefObject } from "react";
import { CircleAlert, PanelRightClose, Send, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import type { ChatMessage } from "./types";

type Props = {
  messages: ChatMessage[];
  draft: string;
  busy: boolean;
  error: string;
  activeFile: string;
  messagesHost: MutableRefObject<HTMLDivElement | null>;
  onDraft: (value: string) => void;
  onSend: (event: FormEvent) => void;
  onRetry: () => void;
  onToggle: () => void;
  onCopy: (code: string) => void;
  onInsert: (code: string, targetFile?: string) => void;
};

export default function Assistant({ messages, draft, busy, error, activeFile, messagesHost, onDraft, onSend, onRetry, onToggle, onCopy, onInsert }: Props) {
  return <aside className="assistant">
    <div className="assistant-heading"><Sparkles size={16} className="assistant-mark" /><div><strong>Assistant</strong><small>Ask about your code</small></div><button title="Collapse assistant" onClick={onToggle}><PanelRightClose size={15} /></button></div>
    <div className="messages" ref={messagesHost}>
      {messages.length === 0 && <div className="assistant-welcome"><Sparkles size={19} /><h2>How can I help?</h2><p>Talk through the task, your approach, or an edge case. I will help you reason about the code.</p><button onClick={() => onDraft("How should I start?")}>How should I start?</button><button onClick={() => onDraft("What edge cases should I consider?")}>Suggest edge cases</button></div>}
      {messages.map((message, index) => <div key={index} className={`chat-message ${message.role}`}>{message.role === "assistant" && <Sparkles size={14} className="small-assistant-mark" />}<div className="bubble"><ReactMarkdown components={{ code({ children, className }) { const code = String(children).replace(/\n$/, ""); const block = Boolean(className) || code.includes("\n"); if (!block) return <code className="inline-code">{children}</code>; const info = className?.replace(/^language-/, "") || "Code"; const targetFile = info.endsWith(".py") ? info : undefined; return <div className="chat-code"><div className="chat-code-tools"><span>{info}</span><button onClick={() => onCopy(code)}>Copy</button><button onClick={() => onInsert(code, targetFile)}>Insert</button></div><pre><code>{code}</code></pre></div>; } }}>{message.content}</ReactMarkdown></div></div>)}
      {busy && <div className="chat-message assistant"><Sparkles size={14} className="small-assistant-mark" /><div className="bubble typing">Thinking...</div></div>}
      {error && <div className="request-error chat-error"><CircleAlert size={14} /><span>{error}</span><button onClick={onRetry}>Retry</button></div>}
    </div>
    <form className="composer" onSubmit={onSend}><textarea value={draft} onChange={(event) => onDraft(event.target.value)} placeholder="Ask about your code..." rows={3} disabled={busy} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><div className="composer-actions"><span>@{activeFile === "task" ? "task" : activeFile}</span><span className="composer-hint">Enter to send</span><button type="submit" aria-label="Send" disabled={!draft.trim() || busy}><Send size={14} /></button></div></form>
  </aside>;
}
