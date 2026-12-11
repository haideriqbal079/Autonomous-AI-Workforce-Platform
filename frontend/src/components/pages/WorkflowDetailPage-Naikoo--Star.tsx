import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { api, type WorkflowDetailResponse } from "../../api/client";
import { agentColor, agentDisplayName, statusLabel } from "../../lib/utils";

function iconForAgent(agent: string) {
  const map: Record<string, string> = {
    project_manager: "📋", research_analyst: "🔍", software_engineer: "💻",
    data_analyst: "📊", code_reviewer: "🛡️", qa_engineer: "✅", orchestrator: "🔄",
  };
  return map[agent] ?? "🤖";
}

export default function WorkflowDetailPage({ workflowId, onBack }: { workflowId: string; onBack: () => void }) {
  const [detail, setDetail] = useState<WorkflowDetailResponse | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setDetail(await api.getWorkflow(workflowId));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflow");
    }
  }, [workflowId]);

  useEffect(() => { void load(); }, [workflowId]);

  if (!detail) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[400px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading workflow…</p>
      </div>
    );
  }

  const running = detail.lock_held;
  const completedTasks = detail.tasks.filter(t => t.status === "done").length;
  const totalTasks = detail.tasks.length;
  const progress = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;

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
        </div>
      </div>

      {error && (
        <div className="error-message">
          {error}
          <button onClick={() => setError("")}>
            <X size={16} />
          </button>
        </div>
      )}

      {/* Progress */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Execution Progress</h3>
            <p>{completedTasks} of {totalTasks} tasks completed</p>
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
            <span>{running ? "Running" : detail.status === "completed" ? "Completed" : "Pending"}</span>
          </div>
        </div>
      </section>

      {/* Tasks */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Task Execution Timeline</h3>
            <p>Watch each agent execute your task</p>
          </div>
        </div>
        <div className="p-4">
          {detail.tasks.length === 0 ? (
            <div className="text-center py-8 text-slate-500">No tasks yet</div>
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
              <h3>Agent Runs</h3>
              <p>Per-agent execution details</p>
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
              <h3>Delivered Artifacts</h3>
              <p>Generated code, reports, and execution outputs</p>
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
