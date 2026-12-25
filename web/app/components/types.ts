export type ChatMessage = { role: "user" | "assistant"; content: string };
export type TestCase = { name?: string; outcome?: string; message?: string; [key: string]: unknown };
export type CandidateErrorDetail = { type: string; file: string; line: number };
export type TaskData = { task?: string; brief: string; files: Record<string, string>; readonly_files: Record<string, string> };
export type TestResult = { status: string; visible_tests: TestCase[]; hidden: { passed: number; failed: number }; error_detail?: CandidateErrorDetail };

export const LANGUAGE_BY_EXTENSION: Record<string, { id: string; label: string }> = {
  py: { id: "python", label: "Python" },
  js: { id: "javascript", label: "JavaScript" },
  ts: { id: "typescript", label: "TypeScript" },
  java: { id: "java", label: "Java" },
  cpp: { id: "cpp", label: "C++" },
  go: { id: "go", label: "Go" },
  html: { id: "html", label: "HTML" },
  css: { id: "css", label: "CSS" },
  json: { id: "json", label: "JSON" },
  md: { id: "markdown", label: "Markdown" },
};

export function languageFor(file: string) {
  const extension = file.split(".").pop()?.toLowerCase() || "";
  return LANGUAGE_BY_EXTENSION[extension] || { id: "plaintext", label: "Plain Text" };
}
