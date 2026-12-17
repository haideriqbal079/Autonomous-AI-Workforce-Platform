import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ApprovalsPage from "./ApprovalsPage";

const apiRequest = vi.hoisted(() => vi.fn());
vi.mock("../../api", () => ({ api: apiRequest }));

const approval = {
  id: "approval-1",
  workflow_id: "workflow-1",
  task_id: null,
  action: "plan_approval",
  payload_ref: "Plan summary",
  status: "pending",
  reason: null,
  requested_at: "2026-12-17T12:00:00Z",
  decided_at: null,
};

describe("ApprovalsPage", () => {
  beforeEach(() => {
    apiRequest.mockImplementation((path: string) => {
      if (path === "/api/approvals") return Promise.resolve({ items: [approval], total: 1 });
      return Promise.resolve({ approval_id: approval.id, status: "approved", workflow_id: approval.workflow_id, workflow_status: "running", plan_revision: null });
    });
  });

  afterEach(() => cleanup());

  it("submits the decision when the user clicks Approve on a pending card", async () => {
    render(<ApprovalsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));

    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith(
      "/api/approvals/approval-1/decision",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "approved", reason: undefined }),
      }),
    ));
  });

  it("shows the reason for a failure escalation in plain language", async () => {
    apiRequest.mockImplementation((path: string) => Promise.resolve(
      path === "/api/approvals"
        ? { items: [{ ...approval, action: "failure_escalation", payload_ref: JSON.stringify({ failed_tasks: [], blocked_gates: [{ title: "Word counter", reason: "QA could not verify the implementation" }] }) }], total: 1 }
        : { approval_id: approval.id, status: "approved", workflow_id: approval.workflow_id, workflow_status: "completed", plan_revision: null },
    ));
    render(<ApprovalsPage />);

    expect(await screen.findByText("Word counter: QA could not verify the implementation")).toBeTruthy();
  });
});
