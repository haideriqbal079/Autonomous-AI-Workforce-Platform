const API = "http://127.0.0.1:8000";

function getToken(): string | null {
  if (typeof localStorage !== "undefined") {
    return localStorage.getItem("ai-workforce.auth.token");
  }
  return null;
}

function setToken(token: string | null): void {
  if (typeof localStorage !== "undefined") {
    if (token) localStorage.setItem("ai-workforce.auth.token", token);
    else localStorage.removeItem("ai-workforce.auth.token");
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

export type {
  ProjectRead,
  ProjectList,
  TaskRead,
  AgentRunRead,
  ArtifactRead,
  DatasetRead,
  LlmUsage,
  PlanRead,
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
