import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import WorkflowDetailPage from "./WorkflowDetailPage";

const apiRequest = vi.hoisted(() => vi.fn());
vi.mock("../../api", () => ({
  api: apiRequest,
  workflowEventsUrl: (id: string) => `/api/workflows/${id}/events`,
}));

class TestWebSocket {
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  close() {}
}

describe("WorkflowDetailPage", () => {
  beforeEach(() => {
    vi.stubGlobal("WebSocket", TestWebSocket);
    apiRequest.mockResolvedValue({
      id: "workflow-1",
      project_id: "project-1",
      goal: "Build a small utility",
      status: "failed",
      tasks: [],
      plan: null,
      agent_runs: [],
      artifacts: [{
        id: "artifact-1",
        kind: "report",
        path: "final_report.json",
        summary: "Workflow failed: LLM provider is not configured.",
        created_by_agent: "orchestrator",
        version: 1,
      }],
      datasets: [],
      usage: { calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
      trace_id: null,
      lock_held: false,
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("explains a planning failure without labeling a finished stream offline or pending", async () => {
    render(<WorkflowDetailPage workflowId="workflow-1" onBack={() => undefined} />);

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Workflow failed: LLM provider is not configured.",
    );
    expect(screen.getByText("No execution tasks were created before the workflow failed")).toBeTruthy();
    expect(screen.getAllByText("Failed", { selector: "span" }).length).toBeGreaterThan(0);
    expect(screen.queryByText("Offline")).toBeNull();
    expect(screen.queryByText("Pending")).toBeNull();
    expect(screen.getByText("Planning failed before execution tasks were created. See the failure details above.")).toBeTruthy();
  });
});
