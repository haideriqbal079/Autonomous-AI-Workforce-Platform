import { useState } from "react";
import { Sparkles, Search, Zap, CircleCheck, Clock3 } from "lucide-react";
import { api, type ProjectRead } from "../../api";
import { agentDisplayName, agentDescription } from "../../lib/utils";

interface GenerateTaskPageProps {
  setPage: (page: string) => void;
  defaultAgent?: string;
}

export default function GenerateTaskPage({ setPage, defaultAgent }: GenerateTaskPageProps) {
  const [request, setRequest] = useState(
    "Analyze quarterly revenue data and produce a summary report with charts."
  );
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [selectedAgent] = useState<string | null>(defaultAgent ?? null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [workflowId, setWorkflowId] = useState<string | null>(null);

  async function createWorkflow(e: React.FormEvent) {
    e.preventDefault();
    if (!request.trim()) return;

    setGenerating(true);
    setError("");
    try {
      let projectId = projects[0]?.id;
      if (!projectId) {
        const created = await api<ProjectRead>("/api/projects", {
          method: "POST",
          body: JSON.stringify({ name: "Default Project", description: "" })
        });
        projectId = created.id;
        setProjects([created, ...projects]);
      }

      const result = await api<any>("/api/workflows", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId,
          goal: request.trim(),
          context: selectedAgent ? `Assigned agent: ${selectedAgent}. ${agentDescription(selectedAgent)}` : ""
        })
      });

      const id = result.workflow_id;
      setWorkflowId(id);
      setPage(`Workflow:${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create workflow");
    } finally {
      setGenerating(false);
    }
  }

  const stepIcons: Record<string, any> = {
    Search, CircleCheck, Zap, Clock3
  };

  return (
    <section className="generator-grid">
      <div className="panel generator-panel">
        <div className="generator-title">
          <div className="generator-icon">
            <Sparkles size={23} />
          </div>
          <div>
            <h2>AI Task Creation</h2>
            <p>
              Describe your goal and the autonomous workforce will
              plan, execute, and deliver results.
            </p>
          </div>
        </div>

        {selectedAgent && (
          <div className="mb-4 p-3 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-sm">
            <span className="font-semibold text-xs text-indigo-400 uppercase tracking-tighter mb-1 block">
              Assigned agent: {agentDisplayName(selectedAgent)}
            </span>
            {agentDescription(selectedAgent)}
          </div>
        )}

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
            {error}
          </div>
        )}

        <form onSubmit={createWorkflow}>
          <label className="block text-xs font-semibold text-slate-300 uppercase tracking-tighter mb-1.5">
            Describe your goal
          </label>
          <textarea
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            rows={7}
            className="w-full min-h-[155px] px-4 py-3 resize-y text-white bg-[#10192b] border border-[#283650] rounded-xl focus:outline-none focus:border-indigo-500"
          />
          <p className="helper-text">
            Include requirements, expected outcomes, and any constraints.
          </p>
          <button
            type="submit"
            disabled={generating}
            className="w-full mt-6 h-11 px-4 py-2 rounded-lg font-semibold bg-gradient-to-r from-indigo-500 to-purple-600 text-white disabled:opacity-55 disabled:cursor-not-allowed transition-all"
          >
            {generating
              ? "Executing task…"
              : (
                <>
                  <Sparkles size={17} />
                  Start AI Execution
                </>
              )}
          </button>
        </form>

        {workflowId && (
          <div className="mt-6 p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm">
            <span className="font-semibold text-xs text-emerald-400 uppercase tracking-tighter mb-1 block">
              Workflow Created
            </span>
            Workflow ID: {workflowId.slice(0, 8)}… — redirecting to execution view…
          </div>
        )}
      </div>

      <div className="panel process-panel">
        <h3 className="font-semibold text-slate-100 mb-2">How your AI workforce works</h3>
        <p className="text-slate-500 text-sm mb-6">Your multi-step intelligent execution workflow.</p>
        {[
          ["01", "Project Manager", "Creates task plan & DAG", "Search"],
          ["02", "Approval Gate", "Human reviews and approves the plan", "CircleCheck"],
          ["03", "Specialist Agents", "Execute tasks in Docker sandbox", "Zap"],
          ["04", "Code Reviewer", "Reviews code quality and security", "CircleCheck"],
          ["05", "QA Engineer", "Runs tests and verifies criteria", "Clock3"]
        ].map(([n, title, desc, iconName]) => {
          const Icon = stepIcons[iconName];
          return (
            <div key={n} className="process-step">
              <span>{n}</span>
              <Icon size={19} />
              <div>
                <strong className="text-sm text-slate-200">{title}</strong>
                <small className="text-slate-500">{desc}</small>
              </div>
            </div>
          );
        })}
        <div className="secure-note">
          <CircleCheck size={17} />
          All code executes only in hardened Docker sandboxes.
        </div>
      </div>
    </section>
  );
}
