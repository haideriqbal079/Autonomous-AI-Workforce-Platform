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

export interface WorkflowDetailResponse {
  id: string;
  project_id: string;
  goal: string;
  status: string;
  tasks: TaskRead[];
  plan: PlanRead | null;
  agent_runs: AgentRunRead[];
  artifacts: ArtifactRead[];
  usage: LlmUsage;
  lock_held: boolean;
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
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  readiness: () => request<ReadinessResponse>("/api/health/ready"),
  listProjects: () => request<ProjectList>("/api/projects"),
  createProject: (data: ProjectCreate) =>
    request<ProjectRead>("/api/projects", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  createWorkflow: (data: WorkflowCreateRequest) =>
    request<WorkflowCreatedResponse>("/api/workflows", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  getWorkflow: (id: string) => request<WorkflowDetailResponse>(`/api/workflows/${id}`),
  getArtifactDiff: (workflowId: string, artifactId: string) =>
    request<ArtifactDiffResponse>(
      `/api/workflows/${workflowId}/artifacts/${artifactId}/diff`,
    ),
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
  return `${protocol}//${window.location.host}/api/workflows/${workflowId}/events`;
}
