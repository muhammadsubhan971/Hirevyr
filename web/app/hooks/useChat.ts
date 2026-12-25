import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import type { ChatMessage } from "../components/types";

const API_URL = "/api";

function requestError(error: unknown) {
  if (error instanceof TypeError) return "Could not reach the chat service. Check that the API is running, then retry.";
  return error instanceof Error ? error.message : "The chat request failed.";
}

export function useChat(task: string, files: Record<string, string>) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const messagesHost = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (messagesHost.current) messagesHost.current.scrollTop = messagesHost.current.scrollHeight;
  }, [messages, busy, error]);

  const request = useCallback(async (conversation: ChatMessage[]) => {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId(), task, files, messages: conversation.slice(-20) }),
      });
      if (!response.ok) {
        let detail = `Request failed (${response.status})`;
        try {
          const body = await response.json();
          if (typeof body.detail === "string") detail = body.detail;
        } catch {}
        throw new Error(detail);
      }
      const data = await response.json();
      if (typeof data.text !== "string") throw new Error("Chat response did not include a reply.");
      setMessages((current) => [...current, { role: "assistant", content: data.text }]);
    } catch (reason) {
      setError(requestError(reason));
    } finally {
      setBusy(false);
    }
  }, [files, task]);

  async function send(event: FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || busy) return;
    const next = [...messages, { role: "user" as const, content }];
    setMessages(next);
    setDraft("");
    await request(next);
  }

  return { messages, draft, setDraft, busy, error, messagesHost, send, retry: () => request(messages) };
}

function sessionId() {
  const key = "hirevyr-chat-session-id";
  let value = sessionStorage.getItem(key);
  if (!value) {
    value = crypto.randomUUID();
    sessionStorage.setItem(key, value);
  }
  return value;
}
