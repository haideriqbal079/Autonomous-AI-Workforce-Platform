import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  api,
  type WorkflowDetailResponse,
  type ArtifactContentResponse,
  type CostSummary,
} from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Badge } from "../../components/ui/Badge";
import { WorkflowTimeline } from "../../components/workflow/WorkflowTimeline";
import { AgentPipeline } from "../../components/workflow/AgentPipeline";
import {
  formatCurrency,
  formatNumber,
  truncateAddress,
} from "../../lib/utils";

interface WorkflowDetailProps {
  onBack: () => void;
}

export default function WorkflowDetailView({ onBack }: WorkflowDetailProps) {
  const { id: workflowId } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<WorkflowDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [costs, setCosts] = useState<CostSummary | null>(null);
  const [selectedArtifact, setSelectedArtifact] = useState<ArtifactContentResponse | null>(null);

  const refresh = useCallback(async () => {
    if (!workflowId) return;
    try {
      const [d, c] = await Promise.all([
        api.getWorkflow(workflowId),
        api.getCosts(workflowId),
      ]);
      setDetail(d);
      setCosts(c);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflow");
    }
  }, [workflowId]);

  useEffect(() => {
    void refresh();
    const interval = setInterval(() => void refresh(), 5000);
    return () => clearInterval(interval);
  }, [workflowId, refresh]);

  const canApprove = detail?.status === "waiting_approval";

  if (!detail) {
    return (
      <div className="flex flex-col items-center justify-center h-[500px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading workflow…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-2">
            <Badge variant={detail.status === "completed" ? "completed" : detail.status === "failed" ? "failed" : detail.status === "waiting_approval" ? "waiting" : "pending"}>
              {detail.status.replace(/_/g, " ").toUpperCase()}
            </Badge>
            {detail.lock_held && (
              <Badge variant="running">RUNNING</Badge>
            )}
          </div>
          <h1 className="text-2xl font-bold text-slate-50 mb-1">{detail.goal}</h1>
          <p className="text-slate-400 text-sm">
            Workflow ID: {truncateAddress(detail.id)} • {detail.usage.calls} LLM calls • {detail.usage.total_tokens} tokens
          </p>
        </div>
        <div className="flex gap-2">
          <Button
            onClick={onBack}
            variant="outline"
            size="sm"
          >
            ← Back to Projects
          </Button>
          {canApprove && (
            <Button
              onClick={() => window.location.hash = "#/approvals"}
              variant="gradient-primary"
              size="sm"
            >
              Go to Approvals
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Agent Pipeline */}
      <Card className="p-0">
        <div className="p-6 border-b border-slate-800">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-semibold text-slate-100">Agent Pipeline</h3>
              <p className="text-sm text-slate-500">Watch each agent execute your task</p>
            </div>
          </div>
        </div>
        <div className="p-6">
          <AgentPipeline
            agents={detail.tasks.reduce<Record<string, { status: "idle" | "active" | "completed" | "failed" | "blocked"; progress: number; currentTask?: string }>>((acc, t) => {
              const status = t.status === "done" ? "completed"
                : t.status === "running" || t.status === "review" ? "active"
                  : t.status === "failed" ? "failed"
                    : t.status === "cancelled" ? "blocked" : "idle";
              acc[t.assigned_agent] = {
                status,
                progress: t.status === "done" ? 100 : t.status === "running" ? 50 : t.status === "failed" ? 0 : 0,
                currentTask: t.title,
              };
              return acc;
            }, {})}
          />
        </div>
      </Card>

      {/* Workflow Timeline */}
      <Card className="p-0 mt-6">
        <div className="p-6 border-b border-slate-800">
          <h3 className="font-semibold text-slate-100">Task Execution</h3>
        </div>
        <div className="p-6">
          <WorkflowTimeline
            tasks={detail.tasks.map((t) => ({ ...t, error: null }))}
          />
        </div>
      </Card>

      {/* Stats & Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        <div className="lg:col-span-3">
          <Card>
            <div className="p-6 border-b border-slate-800">
              <h3 className="font-semibold text-slate-100">Agent Runs</h3>
            </div>
            <div className="p-6">
              {detail.agent_runs.length === 0 ? (
                <div className="text-center py-8 text-slate-500">No agent runs yet</div>
              ) : (
                <div className="space-y-3">
                  {detail.agent_runs.map((run) => (
                    <div key={run.id} className="flex items-center gap-3 p-3 rounded-xl bg-slate-800/50 border border-slate-700/50">
                      <div className={`w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm ${agentColor(run.agent).replace("text-", "bg-").replace("400", "20")}`}>
                        {run.agent.charAt(0).toUpperCase()}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="font-medium text-sm text-slate-200">{agentDisplayName(run.agent)}</div>
                        <div className="text-xs text-slate-500">Attempt 1</div>
                      </div>
                      <Badge variant={run.status === "success" || run.status === "done" ? "completed" : run.status === "failed" ? "failed" : "running"}>
                        {run.status}
                      </Badge>
                      {run.token_usage && (
                        <span className="text-xs text-slate-500">
                          {formatNumber((run.token_usage.total_tokens as number | undefined) ?? 0)} tokens
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card>
            <div className="p-6">
              <h3 className="font-semibold text-slate-100 mb-4">Costs</h3>
              {costs ? (
                <div className="space-y-3">
                  <div className="flex items-baseline gap-1">
                    <span className="text-2xl font-bold text-slate-50">{formatCurrency(costs.cost_usd)}</span>
                    <span className="text-sm text-slate-500">{costs.unpriced_calls > 0 ? ` + ${costs.unpriced_calls} unpriced` : ""}</span>
                  </div>
                  <div className="flex items-center gap-2 text-xs text-slate-500">
                    <span>{costs.calls} calls</span>
                    <span>•</span>
                    <span>{formatNumber(costs.total_tokens)} tokens</span>
                  </div>
                </div>
              ) : (
                <div className="text-center py-4 text-slate-500 text-sm">Loading…</div>
              )}
            </div>
          </Card>
        </div>

        <div className="lg:col-span-1">
          <div className="space-y-6">
            <Card>
              <div className="p-6">
                <h3 className="font-semibold text-slate-100 mb-4">Actions</h3>
                <div className="space-y-2">
                  <button
                    onClick={() => { window.location.hash = `#/workflows/${workflowId}/trace`; }}
                    className="w-full flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 text-sm hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                  >
                    <span>🔍</span>
                    View Trace
                  </button>
                  <button
                    onClick={() => window.location.hash = `#/workflows/${workflowId}/artifacts`}
                    className="w-full flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 text-sm hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                  >
                    <span>📦</span>
                    Browse Artifacts
                  </button>
                </div>
              </div>
            </Card>
          </div>
        </div>
      </div>

      {/* Artifact Modal */}
      {selectedArtifact && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto relative">
            <button
              onClick={() => setSelectedArtifact(null)}
              className="absolute top-4 right-4 p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-700 transition-colors"
              aria-label="Close"
            >
              ✕
            </button>
            <h3 className="font-semibold text-slate-100 mb-4">{selectedArtifact.path.split("/").pop() || selectedArtifact.path}</h3>
            <div className="flex items-center gap-2 mb-4">
              <Badge variant="pending">{selectedArtifact.kind}</Badge>
              <Badge variant="pending">v{selectedArtifact.version}</Badge>
              <span className="text-xs text-slate-500">by {selectedArtifact.created_by_agent}</span>
            </div>
            <div className="bg-slate-800 rounded-lg p-4 overflow-x-auto font-mono text-xs text-slate-300">
              {typeof selectedArtifact.content === "string" ? (
                selectedArtifact.content
              ) : (
                <pre className="text-slate-300">{JSON.stringify(selectedArtifact.content, null, 2)}</pre>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function agentColor(agent: string): string {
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

function agentDisplayName(agent: string): string {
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
