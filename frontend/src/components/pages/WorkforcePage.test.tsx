import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import WorkforcePage from "./WorkforcePage";

const { listAgents } = vi.hoisted(() => ({ listAgents: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { listAgents } }));

describe("WorkforcePage", () => {
  beforeEach(() => listAgents.mockReset());

  it("renders only registered agents returned by the backend", async () => {
    listAgents.mockResolvedValue({ items: [{ name: "qa_engineer", model: "test-model", status: "registered" }] });
    render(<WorkforcePage setPage={vi.fn()} />);
    expect(await screen.findByText("QA Engineer")).toBeTruthy();
    expect(screen.getByText("test-model")).toBeTruthy();
    expect(screen.queryByText("Project Manager")).toBeNull();
  });

  it("explains when no agents are configured", async () => {
    listAgents.mockResolvedValue({ items: [] });
    render(<WorkforcePage setPage={vi.fn()} />);
    expect(await screen.findByText("No agents are registered")).toBeTruthy();
  });
});
