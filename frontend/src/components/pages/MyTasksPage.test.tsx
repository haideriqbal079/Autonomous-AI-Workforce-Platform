import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MyTasksPage from "./MyTasksPage";

const apiRequest = vi.hoisted(() => vi.fn());
vi.mock("../../api", () => ({ api: apiRequest }));

const workflow = {
  id: "workflow-1",
  project_id: "project-1",
  goal: "Build a small utility",
  created_at: "2026-12-17T12:00:00Z",
  updated_at: "2026-12-17T12:00:00Z",
};

describe("MyTasksPage", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiRequest
      .mockResolvedValueOnce({ items: [{ ...workflow, status: "planning" }], total: 1 })
      .mockResolvedValue({ items: [{ ...workflow, status: "failed" }], total: 1 });
  });

  afterEach(() => vi.useRealTimers());

  it("refreshes asynchronously updated workflow statuses", async () => {
    render(<MyTasksPage setPage={() => undefined} />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getAllByText("Planning").length).toBeGreaterThan(0);

    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(screen.getAllByText("Failed").length).toBeGreaterThan(0);
  });
});
