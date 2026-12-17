import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import GenerateTaskPage from "./GenerateTaskPage";

const apiRequest = vi.hoisted(() => vi.fn());
vi.mock("../../api", () => ({ api: apiRequest }));

describe("GenerateTaskPage", () => {
  beforeEach(() => apiRequest.mockImplementation((path: string) => Promise.resolve(
    path === "/api/agents" ? { items: [] } : { checks: { worker: { ok: true } } },
  )));
  afterEach(() => cleanup());

  it("blocks task submission when the required planning agents are unavailable", async () => {
    render(<GenerateTaskPage setPage={() => undefined} />);

    expect(await screen.findByText(/Project Manager and Research Analyst agents are not registered/)).toBeTruthy();
    const submit = screen.getByRole("button", { name: "Agents unavailable" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    await waitFor(() => expect(apiRequest).toHaveBeenCalledWith("/api/agents"));
    expect(apiRequest).toHaveBeenCalledWith("/api/health/ready");
    expect(apiRequest).not.toHaveBeenCalledWith("/api/workflows", expect.anything());
  });

  it("rechecks the backend and enables submission after agents register", async () => {
    let agentCheckCount = 0;
    apiRequest.mockImplementation((path: string) => {
      if (path === "/api/health/ready") return Promise.resolve({ checks: { worker: { ok: true } } });
      agentCheckCount += 1;
      return Promise.resolve(agentCheckCount === 1
        ? { items: [] }
        : { items: [
          { name: "project_manager", model: "configured-model", status: "registered" },
          { name: "research_analyst", model: "configured-model", status: "registered" },
        ] });
    });
    render(<GenerateTaskPage setPage={() => undefined} />);

    await screen.findByRole("button", { name: "Agents unavailable" });
    screen.getByRole("button", { name: "Check again" }).click();

    expect(await screen.findByRole("button", { name: /Start AI Execution/ })).toBeTruthy();
  });

  it("blocks task submission while the worker is offline", async () => {
    apiRequest.mockImplementation((path: string) => Promise.resolve(
      path === "/api/agents"
        ? { items: [
          { name: "project_manager", model: "configured-model", status: "registered" },
          { name: "research_analyst", model: "configured-model", status: "registered" },
        ] }
        : { checks: { worker: { ok: false } } },
    ));
    render(<GenerateTaskPage setPage={() => undefined} />);

    expect(await screen.findByText(/background worker is not connected/i)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Worker offline" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
