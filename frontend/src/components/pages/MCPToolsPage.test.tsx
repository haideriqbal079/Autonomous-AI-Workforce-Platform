import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import MCPToolsPage from "./MCPToolsPage";

const { health, readiness, mcpInventory } = vi.hoisted(() => ({ health: vi.fn(), readiness: vi.fn(), mcpInventory: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { health, readiness, mcpInventory } }));

describe("MCPToolsPage", () => {
  beforeEach(() => {
    health.mockResolvedValue({ status: "ok", environment: "test", version: "0.1.0", dependencies: [] });
    readiness.mockResolvedValue({ status: "ok", checks: { postgres: { ok: true, detail: null } } });
    mcpInventory.mockResolvedValue({ enabled: true, servers: [
      { name: "web-search", enabled: true, status: "configured", tools: [{ name: "search", allowed_agents: ["research_analyst"], risk_class: "auto" }] },
      { name: "filesystem", enabled: false, status: "disabled", tools: [] },
    ] });
  });

  it("renders server statuses from the backend inventory", async () => {
    render(<MCPToolsPage />);
    expect(await screen.findByText("web-search")).toBeTruthy();
    expect(screen.getByText("configured")).toBeTruthy();
    expect(screen.getByText("disabled")).toBeTruthy();
    expect(mcpInventory).toHaveBeenCalledOnce();
  });
});
