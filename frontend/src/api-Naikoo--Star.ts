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

export async function api<T = any>(
  path: string,
  options: any = {}
): Promise<T> {
  const headers: any = {
    "Content-Type": "application/json",
    ...(options.headers || {})
  };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(`${API}${path}`, {
    headers,
    ...options
  });

  if (response.status === 401) {
    setToken(null);
    window.dispatchEvent(new Event("awf:unauthorized"));
    throw new Error("Authentication required");
  }

  if (!response.ok) {
    let message = "Something went wrong.";
    try {
      const errorData = await response.json();
      message =
        errorData.detail ||
        errorData.message ||
        JSON.stringify(errorData);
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
