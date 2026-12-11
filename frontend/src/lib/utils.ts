export function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}

export function formatRelativeTime(isoString: string | null): string {
  if (!isoString) return "never";
  const date = new Date(isoString);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffSecs = Math.floor(diffMs / 1000);
  const diffMins = Math.floor(diffSecs / 60);
  const diffHours = Math.floor(diffMins / 60);
  const diffDays = Math.floor(diffHours / 24);

  if (diffSecs < 10) return "just now";
  if (diffSecs < 60) return `${diffSecs}s ago`;
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString();
}

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 4,
    maximumFractionDigits: 4,
  }).format(value);
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function truncateAddress(value: string, start = 8, end = 8): string {
  if (!value) return "";
  if (value.length <= start + end) return value;
  return `${value.slice(0, start)}…${value.slice(-end)}`;
}

export function statusColor(status: string): string {
  const map: Record<string, string> = {
    pending: "var(--color-slate-500)",
    ready: "var(--color-slate-500)",
    running: "var(--color-blue-500)",
    review: "var(--color-purple-500)",
    done: "var(--color-emerald-500)",
    failed: "var(--color-red-500)",
    cancelled: "var(--color-slate-400)",
    approved: "var(--color-emerald-500)",
    rejected: "var(--color-red-500)",
    waiting_approval: "var(--color-amber-500)",
    planning: "var(--color-slate-500)",
    completed: "var(--color-emerald-500)",
  };
  return map[status] ?? "var(--color-slate-500)";
}

export function statusLabel(status: string): string {
  const map: Record<string, string> = {
    pending: "Pending",
    ready: "Ready",
    running: "Running",
    review: "Review",
    done: "Completed",
    failed: "Failed",
    cancelled: "Cancelled",
    approved: "Approved",
    rejected: "Rejected",
    waiting_approval: "Waiting Approval",
    planning: "Planning",
    completed: "Completed",
  };
  return map[status] ?? status;
}

export function agentColor(agent: string): string {
  const map: Record<string, string> = {
    project_manager: "var(--color-indigo-500)",
    research_analyst: "var(--color-blue-500)",
    software_engineer: "var(--color-purple-500)",
    data_analyst: "var(--color-teal-500)",
    code_reviewer: "var(--color-amber-500)",
    qa_engineer: "var(--color-emerald-500)",
    orchestrator: "var(--color-slate-500)",
  };
  return map[agent] ?? "var(--color-slate-500)";
}

export function agentDisplayName(agent: string): string {
  const map: Record<string, string> = {
    project_manager: "Project Manager",
    research_analyst: "Research Analyst",
    software_engineer: "Software Engineer",
    data_analyst: "Data Analyst",
    code_reviewer: "Code Reviewer",
    qa_engineer: "QA Engineer",
    orchestrator: "Orchestrator",
  };
  return map[agent] ?? agent;
}

export function agentDescription(agent: string): string {
  const map: Record<string, string> = {
    project_manager: "Decomposes goals into task DAGs and replans on failure",
    research_analyst: "Web research, source gathering, and synthesis with citations",
    software_engineer: "Writes code and executes it in a secure Docker sandbox",
    data_analyst: "Analyzes datasets and produces charts and reports",
    code_reviewer: "Independent static review for correctness, security, and quality",
    qa_engineer: "Runs tests and verifies acceptance criteria",
    orchestrator: "Central workflow routing, scheduling, and approval gates",
  };
  return map[agent] ?? "Specialist agent";
}

export function actionLabel(action: string): string {
  const map: Record<string, string> = {
    plan_approval: "Plan Approval",
    failure_escalation: "Failure Escalation",
  };
  return map[action] ?? action;
}

export function iconForAgent(agent: string): string {
  const map: Record<string, string> = {
    project_manager: "📋",
    research_analyst: "🔍",
    software_engineer: "💻",
    data_analyst: "📊",
    code_reviewer: "🛡️",
    qa_engineer: "✅",
    orchestrator: "🔄",
  };
  return map[agent] ?? "🤖";
}