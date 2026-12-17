/**
 * Typed API client. Response types mirror backend Pydantic schemas
 * (docs/REPO_STRUCTURE.md boundary rule). Regenerate/mirror on schema change.
 */

export interface DependencyStatus {
  name: string;
  ok: boolean;
  detail: string | null;
}

export interface HealthResponse {
  status: string;
  environment: string;
  version: string;
  dependencies: DependencyStatus[];
}

export interface ReadinessResponse {
  status: string;
  checks: Record<string, { ok: boolean; detail: string | null }>;
}

export interface AgentRead {
  name: string;
  model: string;
  status: "registered";
}

export interface AgentList {
  items: AgentRead[];
}

export interface McpInventory {
  enabled: boolean;
  servers: Array<{
    name: string;
    enabled: boolean;
    status: "configured" | "disabled" | "built-in";
    tools?: Array<{
      name: string;
      allowed_agents: string[];
      risk_class: string;
    }>;
  }>;
}

export interface ProjectRead {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectList {
  items: ProjectRead[];
  total: number;
}

export interface ProjectCreate {
  name: string;
  description?: string | null;
}

// --- Datasets (mirrors app/schemas/dataset.py) ---

export interface DatasetRead {
  id: string;
  project_id: string;
  /** Set once the dataset is attached to a workflow (attach happens once). */
  workflow_id: string | null;
  name: string;
  content_type: string;
  size_bytes: number;
  row_count: number | null;
  created_at: string;
}

export interface DatasetList {
  items: DatasetRead[];
  total: number;
}

export interface DatasetCreateRequest {
  project_id: string;
  filename: string;
  content: string;
}

// --- Workflows (mirrors app/schemas/workflow.py) ---

export interface LlmUsage {
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface WorkflowCreateRequest {
  project_id: string;
  goal: string;
  context?: string;
  /** Project-owned CSV uploads; attached to this workflow at creation. */
  dataset_ids?: string[];
}

export interface WorkflowCreatedResponse {
  workflow_id: string;
  /** Present only after the Project Manager's plan creates tasks. */
  task_id: string | null;
  status: string;
}

export interface TaskRead {
  id: string;
  title: string;
  status: string;
  assigned_agent: string;
  attempt: number;
  description: string | null;
  acceptance_criteria: string[];
  depends_on: string[];
}

export interface PlanRead {
  /** Plan artifact version (= revision counter). */
  revision: number;
  path: string;
  summary: string | null;
}

export interface AgentRunRead {
  id: string;
  agent: string;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  token_usage: Record<string, unknown>;
}

export interface ArtifactRead {
  id: string;
  kind: string;
  path: string;
  summary: string | null;
  created_by_agent: string | null;
  /** Producing task attempt (1 for the first implementation). */
  version: number;
}

export interface ArtifactVersionRead {
  id: string;
  version: number;
  kind: string;
  path: string;
  summary: string | null;
  created_by_agent: string | null;
}

export interface ArtifactDiffResponse {
  artifact: ArtifactVersionRead;
  previous: ArtifactVersionRead | null;
  diff: string;
  truncated: boolean;
  unavailable_reason: string | null;
}

export interface ArtifactContentResponse {
  id: string;
  kind: string;
  path: string;
  summary: string | null;
  created_by_agent: string | null;
  version: number;
  /** JSON payload; chart data artifacts carry `{mime_type, data_base64, ...}`. */
  content: unknown;
}

export interface WorkflowDetailResponse {
  id: string;
  project_id: string;
  goal: string;
  status: string;
  tasks: TaskRead[];
  plan: PlanRead | null;
  agent_runs: AgentRunRead[];
  artifacts: ArtifactRead[];
  datasets: DatasetRead[];
  usage: LlmUsage;
  /** Deterministic trace id linking LLM/tool calls and audit rows. */
  trace_id: string | null;
  lock_held: boolean;
}

// --- Observability (mirrors app/schemas/observability.py) ---

export interface CostBreakdown {
  key: string;
  label: string | null;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  /** Calls whose model has no configured price (never guessed into cost_usd). */
  unpriced_calls: number;
}

export interface CostSummary {
  scope: "workflow" | "workspace";
  workflow_id: string | null;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  unpriced_calls: number;
  by_model: CostBreakdown[];
  by_agent: CostBreakdown[];
  by_workflow: CostBreakdown[];
}

export interface AuditEventRead {
  id: string;
  workflow_id: string | null;
  actor: string;
  event_type: string;
  payload: Record<string, unknown>;
  trace_id: string | null;
  created_at: string;
}

export interface AuditEventList {
  items: AuditEventRead[];
  total: number;
}

export interface LlmCallRead {
  id: string;
  agent_run_id: string | null;
  workflow_id: string | null;
  provider: string | null;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number | null;
  latency_ms: number | null;
  status: string;
  error: string | null;
  trace_id: string | null;
  span_id: string | null;
  parent_span_id: string | null;
  created_at: string;
}

export interface ToolCallRead {
  id: string;
  agent_run_id: string;
  tool_name: string;
  args_digest: string | null;
  result_status: string;
  duration_ms: number | null;
  trace_id: string | null;
  span_id: string | null;
  parent_span_id: string | null;
  created_at: string;
}

export interface WorkflowTrace {
  workflow_id: string;
  trace_id: string;
  llm_calls: LlmCallRead[];
  tool_calls: ToolCallRead[];
  audit_events: AuditEventRead[];
}

// --- Approvals (mirrors app/schemas/approval.py) ---

export interface ApprovalRead {
  id: string;
  workflow_id: string;
  task_id: string | null;
  action: string;
  payload_ref: string | null;
  status: string;
  requested_at: string;
  decided_at: string | null;
  reason: string | null;
}

export interface ApprovalListResponse {
  items: ApprovalRead[];
  total: number;
}

export interface ApprovalDecisionRequest {
  decision: "approved" | "rejected";
  reason?: string;
}

export interface ApprovalDecisionResponse {
  approval_id: string;
  status: string;
  workflow_id: string;
  workflow_status: string;
  plan_revision: number | null;
}

export interface WorkflowEventMessage {
  id: string;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

// --- Authentication (mirrors app/schemas/auth.py) ---

export interface CurrentUser {
  id: string;
  email: string;
  role: string;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: CurrentUser;
}

export interface UserRead {
  id: string;
  email: string;
  role: string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface UserList {
  items: UserRead[];
  total: number;
}

export interface UserCreate {
  email: string;
  password: string;
  role: string;
}

export interface UserUpdate {
  role?: string;
  is_active?: boolean;
}

/**
 * Access-token storage. The token lives in localStorage so a reload keeps the
 * session; it is never embedded in the build. A 401 clears it and notifies the
 * app, which returns to the login screen.
 */
// Share the token key and expiry event with the active App.tsx login flow.
// A separate key here made protected pages send requests without the login token.
const TOKEN_KEY = "awf_token";
export const AUTH_UNAUTHORIZED_EVENT = "awf:unauthorized";

function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

let accessToken: string | null = readStoredToken();

export function getAccessToken(): string | null {
  // The active app's login flow uses the legacy API module to write the same
  // localStorage key. Read it at request time so login after initial app load
  // is visible here without requiring a page reload.
  try {
    accessToken = window.localStorage.getItem(TOKEN_KEY);
  } catch {
    // Keep the in-memory token when browser storage is unavailable.
  }
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage disabled: the in-memory token still works for this tab */
  }
}

export function clearAccessToken(): void {
  setAccessToken(null);
}

class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    if (response.status === 401) {
      clearAccessToken();
      window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT));
    }
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  // --- auth ---
  login: (email: string, password: string) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<CurrentUser>("/api/auth/me"),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>("/api/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  listUsers: () => request<UserList>("/api/auth/users"),
  createUser: (data: UserCreate) =>
    request<UserRead>("/api/auth/users", { method: "POST", body: JSON.stringify(data) }),
  updateUser: (userId: string, data: UserUpdate) =>
    request<UserRead>(`/api/auth/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  resetUserPassword: (userId: string, password: string) =>
    request<void>(`/api/auth/users/${userId}/password`, {
      method: "POST",
      body: JSON.stringify({ password }),
    }),

  health: () => request<HealthResponse>("/api/health"),
  readiness: () => request<ReadinessResponse>("/api/health/ready"),
  listAgents: () => request<AgentList>("/api/agents"),
  mcpInventory: () => request<McpInventory>("/api/integrations/mcp"),
  listProjects: () => request<ProjectList>("/api/projects"),
  createProject: (data: ProjectCreate) =>
    request<ProjectRead>("/api/projects", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // --- datasets (Data Analyst inputs) ---
  listDatasets: (projectId: string) =>
    request<DatasetList>(`/api/datasets?project_id=${encodeURIComponent(projectId)}`),
  uploadDataset: (data: DatasetCreateRequest) =>
    request<DatasetRead>("/api/datasets", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  createWorkflow: (data: WorkflowCreateRequest) =>
    request<WorkflowCreatedResponse>("/api/workflows", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  getWorkflow: (id: string) => request<WorkflowDetailResponse>(`/api/workflows/${id}`),
  getWorkflowTrace: (id: string) =>
    request<WorkflowTrace>(`/api/workflows/${id}/trace`),
  getArtifactContent: (workflowId: string, artifactId: string) =>
    request<ArtifactContentResponse>(
      `/api/workflows/${workflowId}/artifacts/${artifactId}`,
    ),
  getArtifactDiff: (workflowId: string, artifactId: string) =>
    request<ArtifactDiffResponse>(
      `/api/workflows/${workflowId}/artifacts/${artifactId}/diff`,
    ),
  getCosts: (workflowId?: string) =>
    request<CostSummary>(
      `/api/costs${workflowId ? `?workflow_id=${encodeURIComponent(workflowId)}` : ""}`,
    ),
  listAuditEvents: (params: {
    workflow_id?: string;
    actor?: string;
    event_type?: string;
    limit?: number;
    offset?: number;
  } = {}) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    const suffix = query.toString();
    return request<AuditEventList>(`/api/audit${suffix ? `?${suffix}` : ""}`);
  },
  resumeWorkflow: (id: string) =>
    request<WorkflowDetailResponse>(`/api/workflows/${id}/resume`, { method: "POST" }),
  listApprovals: (status?: string) =>
    request<ApprovalListResponse>(
      `/api/approvals${status ? `?status=${encodeURIComponent(status)}` : ""}`,
    ),
  decideApproval: (approvalId: string, data: ApprovalDecisionRequest) =>
    request<ApprovalDecisionResponse>(`/api/approvals/${approvalId}/decision`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
};

/** WebSocket URL for the workflow event stream (audit replay + live pub/sub). */
export function workflowEventsUrl(workflowId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const token = getAccessToken();
  const query = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${protocol}//${window.location.host}/api/workflows/${workflowId}/events${query}`;
}
