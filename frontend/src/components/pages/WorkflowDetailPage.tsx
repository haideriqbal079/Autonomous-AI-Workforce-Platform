import { useCallback, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { api, type WorkflowDetailResponse, workflowEventsUrl } from "../../api";
import { agentColor, agentDisplayName, statusLabel } from "../../lib/utils";

interface WorkflowDetailPageProps {
  workflowId: string;
  onBack: () => void;
}

function iconForAgent(agent: string) {
  const map: Record<string, string> = {
    project_manager: "📋", research_analyst: "🔍", software_engineer: "💻",
    data_analyst: "📊", code_reviewer: "🛡️", qa_engineer: "✅", orchestrator: "🔄"
  };
  return map[agent] ?? "🤖";
}

const TERMINAL_EVENTS = new Set(["research_completed", "research_failed"]);
const TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled"]);

export default function WorkflowDetailPage({ workflowId, onBack }: WorkflowDetailPageProps) {
  const [detail, setDetail] = useState<WorkflowDetailResponse | null>(null);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  const load = useCallback(async () => {
    try {
      setDetail(await api<WorkflowDetailResponse>(`/api/workflows/${workflowId}`));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflow");
    }
  }, [workflowId]);

  // Initial load
  useEffect(() => {
    void load();
  }, [workflowId, load]);

  // WebSocket connection for live updates
  useEffect(() => {
    const url = workflowEventsUrl(workflowId);
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => setConnected(true);
    ws.onclose = () => {
      setConnected(false);
      wsRef.current = null;
    };
    ws.onerror = () => {
      setConnected(false);
    };

    ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        setDetail((prev) => {
          if (!prev) return prev;
          const updated: WorkflowDetailResponse = { ...prev };

          // Update workflow-level status
          if (message.event_type === "workflow_started" || message.event_type === "workflow_resumed") {
            updated.status = "running";
          } else if (message.event_type === "plan_created") {
            updated.status = "waiting_approval";
          } else if (TERMINAL_EVENTS.has(message.event_type)) {
            updated.status = message.event_type === "research_completed" ? "completed" : "failed";
          }

          const payload = message.payload || {};

          // Task started
          if (message.event_type === "task_started" && payload.task_id) {
            const existing = updated.tasks.find((t) => t.id === payload.task_id);
            if (existing) {
              existing.status = "running";
              existing.attempt = payload.attempt ?? existing.attempt;
            } else {
              updated.tasks.push({
                id: payload.task_id,
                title: payload.title || "Untitled task",
                status: "running",
                assigned_agent: payload.agent || "unknown",
                attempt: payload.attempt ?? 1,
                description: payload.description || "",
                acceptance_criteria: [],
                depends_on: []
              });
            }
          }

          // Task completed
          if (message.event_type === "task_completed" && payload.task_id) {
            const task = updated.tasks.find((t) => t.id === payload.task_id);
            if (task) {
              task.status = "done";
            }
            if (payload.artifact_id) {
              updated.artifacts = updated.artifacts || [];
              // artifact will be populated on refresh; mark as pending
              updated.artifacts.push({
                id: payload.artifact_id,
                kind: "other",
                path: "",
                summary: "Task output",
                created_by_agent: payload.agent,
                version: 1
              });
            }
          }

          // Task failed
          if (message.event_type === "task_failed" && payload.task_id) {
            const task = updated.tasks.find((t) => t.id === payload.task_id);
            if (task) {
              task.status = "failed";
            }
          }

          return updated;
        });
        // The terminal event follows the committed workflow outcome and report.
        // Refresh once to show that persisted detail alongside the new status.
        if (TERMINAL_EVENTS.has(message.event_type)) void load();
      } catch {
        // ignore malformed messages
      }
    };

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [workflowId, load]);

  // Periodic refresh while running (falls back if WebSocket misses events)
  useEffect(() => {
    if (!detail || detail.status === "completed" || detail.status === "failed" || detail.status === "cancelled") {
      return;
    }
    const interval = setInterval(() => {
      void load();
    }, 5000);
    return () => clearInterval(interval);
  }, [detail, load]);

  if (!detail) {
    if (error) {
      return (
        <div className="flex flex-col items-center justify-center min-h-[400px]">
          <div className="w-16 h-16 rounded-2xl bg-red-500/20 text-red-400 flex items-center justify-center mx-auto mb-4">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
          </div>
          <h3 className="text-red-400 font-semibold text-sm mb-2">Unable to load workflow</h3>
          <p className="text-slate-500 text-xs mb-6">{error}</p>
          <button
            onClick={onBack}
            className="text-sm text-indigo-400 hover:text-indigo-300"
          >
            ← Back to Dashboard
          </button>
        </div>
      );
    }
    return (
      <div className="flex flex-col items-center justify-center min-h-[400px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading workflow…</p>
      </div>
    );
  }

  const running = detail.lock_held;
  const terminal = TERMINAL_STATUSES.has(detail.status);
  const completedTasks = detail.tasks.filter((t) => t.status === "done").length;
  const totalTasks = detail.tasks.length;
  const progress = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;
  const failureSummary = detail.status === "failed"
    ? detail.artifacts.find((artifact) => artifact.kind === "report")?.summary
    : null;
  const progressStatus = running
    ? "Running"
    : detail.status === "completed"
      ? "Completed"
      : detail.status === "failed"
        ? "Failed"
        : detail.status === "cancelled"
          ? "Cancelled"
          : detail.status === "planning"
            ? "Planning"
            : detail.status === "waiting_approval"
              ? "Waiting for approval"
              : "Queued";

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <button onClick={onBack} className="text-sm text-indigo-400 hover:text-indigo-300 mb-2 flex items-center gap-1">
            <X size={14} /> Back to Dashboard
          </button>
          <div className="eyebrow mb-1">
            ✦ WORKFLOW EXECUTION
          </div>
          <h1 className="text-slate-50 font-750">{detail.goal}</h1>
          <p className="text-slate-400 text-sm">
            Workflow ID: {detail.id.slice(0, 8)}… • {detail.usage.calls} LLM calls • {detail.usage.total_tokens} tokens
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border ${detail.status === "completed" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : detail.status === "failed" ? "bg-red-500/10 text-red-400 border-red-500/30" : detail.status === "waiting_approval" ? "bg-amber-500/10 text-amber-400 border-amber-500/30" : detail.status === "running" ? "bg-blue-500/10 text-blue-400 border-blue-500/30" : "bg-slate-500/10 text-slate-400 border-slate-500/30"}`}>
            {statusLabel(detail.status)}
          </span>
          {running && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border bg-blue-500/10 text-blue-400 border-blue-500/30 animate-pulse">Running</span>
          )}
          {!terminal && (
            <span
              title={connected ? "Receiving live workflow events" : "Workflow details refresh automatically"}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border ${connected ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : "bg-slate-500/10 text-slate-400 border-slate-500/30"}`}
            >
              {connected ? "Live" : "Auto-refresh"}
            </span>
          )}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm mb-4">
          {error}
        </div>
      )}

      {/* Waiting for approval banner */}
      {detail.status === "waiting_approval" && (
        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-sm mb-4">
          <span className="font-semibold text-xs text-amber-400 uppercase tracking-tighter mb-1 block">Waiting for your decision</span>
          The Project Manager has created a plan. Go to <span className="text-indigo-400 underline">Approvals</span> to approve or reject it before execution begins.
        </div>
      )}

      {detail.status === "failed" && (
        <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-200">
          <strong className="mb-1 block text-red-300">Workflow stopped before completion</strong>
          {failureSummary || "The workflow failed before producing a final result. Open the trace to review the recorded error."}
        </div>
      )}

      {/* Progress */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Execution Progress</h3>
            <p className="text-slate-500 text-sm">
              {totalTasks > 0
                ? `${completedTasks} of ${totalTasks} tasks completed`
                : detail.status === "failed"
                  ? "No execution tasks were created before the workflow failed"
                  : detail.status === "planning" || detail.status === "running"
                    ? "The Project Manager is preparing the execution plan"
                    : "No execution tasks were created"}
            </p>
          </div>
        </div>
        <div className="p-4">
          <div className="w-full h-2 bg-[#303c55] rounded-full overflow-hidden mb-3">
            <div
              className="h-full bg-gradient-to-r from-indigo-500 to-purple-600"
              style={{ width: `${progress}%` }}
            />
          </div>
          <div className="flex justify-between text-xs text-slate-500">
            <span>{progress}% complete</span>
            <span>{progressStatus}</span>
          </div>
        </div>
      </section>

      {/* Tasks */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Task Execution Timeline</h3>
            <p className="text-slate-500 text-sm">Watch each agent execute your task</p>
          </div>
        </div>
        <div className="p-4">
          {detail.tasks.length === 0 ? (
            <div className="text-center py-8 text-slate-500">
              {detail.status === "failed"
                ? "Planning failed before execution tasks were created. See the failure details above."
                : detail.status === "planning" || detail.status === "running"
                  ? "The execution plan is being prepared. Tasks will appear here when planning finishes."
                  : "No execution tasks were created for this workflow."}
            </div>
          ) : (
            <div className="space-y-3">
              {detail.tasks.map((t) => (
                <div key={t.id} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]/50">
                  <div className={`w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm ${agentColor(t.assigned_agent).replace("text-", "bg-").replace("400", "20")}`}>
                    {iconForAgent(t.assigned_agent)}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-0.5">
                      <span className="text-xs font-bold" style={{ color: agentColor(t.assigned_agent) }}>
                        {agentDisplayName(t.assigned_agent)}
                      </span>
                      <span className={`text-[10px] font-bold border rounded-full px-1.5 py-0.5 ${
                        t.status === "done"
                          ? "text-emerald-400 border-emerald-500/30"
                          : t.status === "running"
                          ? "text-blue-400 border-blue-500/30"
                          : t.status === "failed"
                          ? "text-red-400 border-red-500/30"
                          : t.status === "waiting_approval"
                          ? "text-amber-400 border-amber-500/30"
                          : "text-slate-500 border-slate-600/30"
                      }`}>
                        {statusLabel(t.status)}
                      </span>
                      {t.attempt > 1 && (
                        <span className="text-[10px] text-slate-500">Attempt {t.attempt}</span>
                      )}
                    </div>
                    <h4 className="font-medium text-base text-slate-200 mb-1">{t.title}</h4>
                    {t.description && (
                      <p className="text-xs text-slate-500 mb-2 line-clamp-2">{t.description}</p>
                    )}
                    <div className="flex items-center gap-3 text-xs text-slate-500 mb-2">
                      <span>{t.depends_on.length} dependencies</span>
                      {t.acceptance_criteria.length > 0 && (
                        <span className="flex items-center gap-1">
                          <span className="text-purple-400">✓</span>
                          {t.acceptance_criteria.length} criteria
                        </span>
                      )}
                    </div>
                  </div>
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border ${t.status === "done" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : t.status === "failed" ? "bg-red-500/10 text-red-400 border-red-500/30" : t.status === "running" ? "bg-blue-500/10 text-blue-400 border-blue-500/30" : "bg-slate-500/10 text-slate-400 border-slate-500/30"}`}>
                    {statusLabel(t.status)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Agent Runs */}
      {detail.agent_runs.length > 0 && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h3 className="font-semibold text-slate-100">Agent Runs</h3>
              <p className="text-slate-500 text-sm">Per-agent execution details</p>
            </div>
          </div>
          <div className="p-4">
            <div className="space-y-3">
              {detail.agent_runs.map((run) => (
                <div key={run.id} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]/50">
                  <div className={`w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm ${agentColor(run.agent).replace("text-", "bg-").replace("400", "20")}`}>
                    {run.agent.charAt(0).toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium text-sm text-slate-200">{agentDisplayName(run.agent)}</div>
                    <div className="text-xs text-slate-500">Attempt #{(run.token_usage as Record<string, unknown>)?.attempt as number ?? 1}</div>
                  </div>
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border ${run.status === "done" || run.status === "completed" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : run.status === "failed" ? "bg-red-500/10 text-red-400 border-red-500/30" : "bg-blue-500/10 text-blue-400 border-blue-500/30"}`}>
                    {statusLabel(run.status)}
                  </span>
                  {run.token_usage && (
                    <span className="text-xs text-slate-500">{new Intl.NumberFormat("en-US").format(((run.token_usage as Record<string, unknown>).total_tokens as number) ?? 0)} tokens</span>
                  )}
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {/* Artifacts */}
      {detail.artifacts.length > 0 && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h3 className="font-semibold text-slate-100">Delivered Artifacts</h3>
              <p className="text-slate-500 text-sm">Generated code, reports, and execution outputs</p>
            </div>
          </div>
          <div className="p-4">
            <div className="space-y-2">
              {detail.artifacts.map((a) => (
                <div key={a.id} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]/50">
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold" style={{ backgroundColor: "rgba(99, 102, 241, 0.2)", color: "var(--color-indigo-400)" }}>
                    {a.kind.charAt(0).toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium text-sm text-slate-200 truncate">{a.path.split("/").pop() ?? a.path}</div>
                    <div className="text-xs text-slate-500">{a.kind} • v{a.version} • by {a.created_by_agent}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
