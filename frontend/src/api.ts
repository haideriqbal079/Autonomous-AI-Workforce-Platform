// Default to the same origin so Vite's /api proxy and production reverse
// proxies are respected. Set VITE_API_BASE_URL only when frontend/backend are
// intentionally hosted on different origins.
const API = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

function getToken(): string | null {
  if (typeof localStorage !== "undefined") {
    return localStorage.getItem("awf_token");
  }
  return null;
}

function setToken(token: string | null): void {
  if (typeof localStorage !== "undefined") {
    if (token) localStorage.setItem("awf_token", token);
    else localStorage.removeItem("awf_token");
  }
}

export async function api<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${API}${path}`, {
    ...options,
    headers
  });

  if (response.status === 401) {
    setToken(null);
    window.dispatchEvent(new Event("awf:unauthorized"));
    throw new Error("Authentication required");
  }

  if (!response.ok) {
    let message = "Something went wrong.";
    try {
      const errorData: unknown = await response.json();
      if (typeof errorData === "object" && errorData !== null) {
        const record = errorData as Record<string, unknown>;
        const detail = record.detail ?? record.message;
        message = typeof detail === "string" ? detail : JSON.stringify(errorData);
      } else {
        message = JSON.stringify(errorData);
      }
    } catch {
      message = await response.text();
    }
    throw new Error(message);
  }

  if (response.status === 204) return null as T;
  return response.json();
}

export { getToken, setToken };

/** WebSocket URL for the workflow event stream (audit replay + live pub/sub). */
export function workflowEventsUrl(workflowId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const token = getToken();
  const query = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${protocol}//${window.location.host}/api/workflows/${workflowId}/events${query}`;
}

export type {
  ProjectRead,
  ProjectList,
  TaskRead,
  AgentRunRead,
  ArtifactRead,
  DatasetRead,
  LlmUsage,
  PlanRead,
  WorkflowSummaryRead,
  WorkflowListResponse,
  WorkflowDetailResponse,
  WorkflowCreatedResponse,
  CostBreakdown,
  CostSummary,
  AuditEventRead,
  AuditEventList,
  ApprovalRead,
  ApprovalListResponse,
  UserRead,
  UserList,
  CurrentUser,
  TokenResponse,
  LlmCallRead,
  ToolCallRead,
  WorkflowTrace
} from "./types";
