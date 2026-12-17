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
  version: number;
}

export interface DatasetRead {
  id: string;
  project_id: string;
  workflow_id: string | null;
  name: string;
  content_type: string;
  size_bytes: number;
  row_count: number | null;
  created_at: string;
}

export interface LlmUsage {
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface PlanRead {
  revision: number;
  path: string;
  summary: string | null;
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
  trace_id: string | null;
  lock_held: boolean;
}

export interface WorkflowSummaryRead {
  id: string;
  project_id: string;
  goal: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface WorkflowListResponse {
  items: WorkflowSummaryRead[];
  total: number;
}

export interface WorkflowCreatedResponse {
  workflow_id: string;
  task_id: string | null;
  status: string;
}

export interface CostBreakdown {
  key: string;
  label: string | null;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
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
