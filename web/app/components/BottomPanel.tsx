import { MutableRefObject, RefObject } from "react";
import { Check, ChevronDown, CircleAlert, CircleCheck, CircleX } from "lucide-react";
import type { ImperativePanelHandle } from "react-resizable-panels";
import type { TestResult } from "./types";

type Props = {
  panelRef: RefObject<ImperativePanelHandle | null>;
  panelTab: "terminal" | "tests";
  onPanelTab: (tab: "terminal" | "tests") => void;
  terminalHost: MutableRefObject<HTMLDivElement | null>;
  testError: string;
  testResult: TestResult | null;
  onRun: () => void;
};

export default function BottomPanel({ panelRef, panelTab, onPanelTab, terminalHost, testError, testResult, onRun }: Props) {
  const passed = Boolean(testResult?.visible_tests.length) && testResult!.visible_tests.every((test) => test.outcome === "passed");
  return <div className="bottom-shell">
    <div className="bottom-tabs"><button className={panelTab === "terminal" ? "selected" : ""} onClick={() => onPanelTab("terminal")}>TERMINAL</button><button className={panelTab === "tests" ? "selected" : ""} onClick={() => onPanelTab("tests")}>TEST RESULTS</button><button className="panel-close" title="Collapse bottom panel" onClick={() => panelRef.current?.collapse()}><ChevronDown size={15} /></button></div>
    <div className="bottom-content"><div className={`terminal-host ${panelTab === "terminal" ? "" : "pane-hidden"}`} ref={terminalHost} /><div className={`test-output ${panelTab === "tests" ? "" : "pane-hidden"}`}>
      {testError ? <div className="request-error"><CircleAlert size={15} /><span>{testError}</span><button onClick={onRun}>Retry</button></div> : testResult?.error_detail ? <div className="request-error"><CircleAlert size={15} /><span>{testResult.error_detail.type} in {testResult.error_detail.file}:{testResult.error_detail.line}</span></div> : testResult ? <><div className="test-summary"><span className={passed ? "ok" : "bad"}>{passed ? <Check size={14} /> : <CircleAlert size={14} />}{passed ? "Visible tests passed" : "Visible tests need attention"}</span><span>{testResult.visible_tests.filter((test) => test.outcome === "passed").length}/{testResult.visible_tests.length} passed</span></div>{testResult.visible_tests.map((test, index) => <div className="test-line" key={`${test.name}-${index}`}>{test.outcome === "passed" ? <CircleCheck size={14} className="ok" /> : <CircleX size={14} className="bad" />}<span>{test.name || `Visible test ${index + 1}`}</span><span className="test-detail">{test.message || test.outcome}</span></div>)}</> : <p className="empty-tests">Run tests to see visible test results.</p>}
    </div></div>
  </div>;
}
