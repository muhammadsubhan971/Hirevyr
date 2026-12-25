const API_URL = "/api";

export function getSessionId() {
  const key = "hirevyr-chat-session-id";
  let value = sessionStorage.getItem(key);
  if (!value) {
    value = crypto.randomUUID();
    sessionStorage.setItem(key, value);
  }
  return value;
}

export function recordEvent(type: "code_insert" | "code_edit", file: string, code: string) {
  void fetch(`${API_URL}/events`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: getSessionId(),
      type,
      data: type === "code_insert" ? { file, code } : { file, snapshot: code },
    }),
  }).catch(() => undefined);
}
