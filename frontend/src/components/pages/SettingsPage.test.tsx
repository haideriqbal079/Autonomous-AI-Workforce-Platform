import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import SettingsPage from "./SettingsPage";

const { health, readiness } = vi.hoisted(() => ({ health: vi.fn(), readiness: vi.fn() }));
vi.mock("../../api/client", () => ({ api: { health, readiness } }));

describe("SettingsPage", () => {
  beforeEach(() => {
    health.mockResolvedValue({ status: "ok", environment: "development", version: "0.1.0", dependencies: [] });
    readiness.mockResolvedValue({ status: "degraded", checks: { postgres: { ok: false, detail: "ConnectionRefusedError" }, redis: { ok: true, detail: null }, worker: { ok: false, detail: "No active arq worker heartbeat" } } });
  });

  it("shows real backend readiness and supports refresh and return navigation", async () => {
    const onBack = vi.fn();
    render(<SettingsPage onBack={onBack} />);
    expect(await screen.findByText(/Unavailable · ConnectionRefusedError/)).toBeTruthy();
    expect(screen.getByText("Connected")).toBeTruthy();
    expect(screen.getByText(/No active arq worker heartbeat/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Refresh status/ }));
    await waitFor(() => expect(readiness).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Back to dashboard" }));
    expect(onBack).toHaveBeenCalledOnce();
  });
});
