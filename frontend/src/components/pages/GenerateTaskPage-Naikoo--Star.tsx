import React, { useState } from "react";
import { Sparkles, ArrowUpRight } from "lucide-react";
import { api } from "../../api/client";
import { HeroBanner } from "../ui/HeroBanner";
import { Panel } from "../ui/Panel";

interface GenerateTaskPageProps {
  setPage: (page: string) => void;
}

export default function GenerateTaskPage({ setPage }: GenerateTaskPageProps) {
  const [goal, setGoal] = useState("");
  const [context, setContext] = useState("");
  const [selectedAgent, setSelectedAgent] = useState("project_manager");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const AGENT_TYPES: Array<{ id: string; name: string; desc: string; Icon: typeof Sparkles; color: string }> = [
    { id: "project_manager", name: "Project Manager", desc: "Decomposes goals into task DAGs", Icon: Sparkles, color: "#818cf8" },
    { id: "research_analyst", name: "Research Analyst", desc: "Web research and synthesis", Icon: Sparkles, color: "#60a5fa" },
    { id: "software_engineer", name: "Software Engineer", desc: "Writes and runs code", Icon: Sparkles, color: "#c4b5fd" },
    { id: "data_analyst", name: "Data Analyst", desc: "Analyzes datasets and reports", Icon: Sparkles, color: "#34d399" },
    { id: "code_reviewer", name: "Code Reviewer", desc: "Static review and quality", Icon: Sparkles, color: "#fbbf64" },
    { id: "qa_engineer", name: "QA Engineer", desc: "Tests and acceptance criteria", Icon: Sparkles, color: "#34d399" },
  ];

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!goal.trim()) {
      setError("Please describe your goal.");
      return;
    }
    setGenerating(true);
    setError("");
    setSuccess("");
    try {
      const result = await api.createWorkflow({
        project_id: "",
        goal: goal.trim(),
        context: context.trim() || undefined,
      });
      setSuccess(`Workflow created: ${result.workflow_id}`);
      setGoal("");
      setContext("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task");
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div className="error-message">
          {error}
          <button onClick={() => setError("")}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
      )}
      {success && (
        <div className="p-4 rounded-xl bg-green-500/10 border border-green-500/30 text-green-400 text-sm mb-6">
          {success}
        </div>
      )}

      <HeroBanner
        title="Create a new task"
        subtitle="Describe your goal in plain language and your AI workforce will decompose it into executable steps."
        label="TASK GENERATOR"
        actionLabel="Back to Dashboard"
        onAction={() => setPage("Dashboard")}
      />

      <div className="generator-grid">
        <Panel>
          <div className="generator-title">
            <div className="generator-icon">
              <Sparkles size={23} />
            </div>
            <div>
              <h2>AI Task Creation</h2>
              <p>Tell your agent what you want to accomplish.</p>
            </div>
          </div>

          <form onSubmit={submit}>
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5">
                  Goal
                </label>
                <textarea
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  rows={6}
                  placeholder="e.g. Analyze Q3 sales data and produce a regional revenue report"
                  className="w-full min-h-[150px] px-4 py-3 rounded-xl text-white bg-[#10192b] border border-[#283650] focus:outline-none focus:border-indigo-500 disabled:opacity-50"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5">
                  Additional Context (optional)
                </label>
                <textarea
                  value={context}
                  onChange={(e) => setContext(e.target.value)}
                  rows={4}
                  placeholder="Any extra constraints, data sources, or preferences..."
                  className="w-full min-h-[100px] px-4 py-3 rounded-xl text-white bg-[#10192b] border border-[#283650] focus:outline-none focus:border-indigo-500 disabled:opacity-50"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5">
                  Primary Agent
                </label>
                <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                  {AGENT_TYPES.map((a) => (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() => setSelectedAgent(a.id)}
                      className={`p-3 rounded-xl border text-left transition-all ${selectedAgent === a.id ? "border-indigo-500 bg-indigo-500/10 text-indigo-400 shadow-lg shadow-indigo-500/20" : "border-[#283650] bg-transparent text-[#9ba9c1] hover:border-[#53618a] hover:text-white"}`}
                    >
                      <div className="flex items-center gap-2 mb-1">
                        <a.Icon size={16} style={{ color: a.color }} />
                        <span className="text-sm font-medium">{a.name}</span>
                      </div>
                      <p className="text-[10px] text-[#74839e]">{a.desc}</p>
                    </button>
                  ))}
                </div>
              </div>

              <button
                type="submit"
                className="generate-btn w-full"
                disabled={generating || !goal.trim()}
              >
                {generating ? (
                  <>
                    <svg className="animate-spin -ml-1 mr-2 h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                    </svg>
                    Creating workflow…
                  </>
                ) : (
                  <>
                    <Sparkles size={17} />
                    Create Task
                    <ArrowUpRight size={16} />
                  </>
                )}
              </button>
              {!generating && !goal.trim() && (
                <p className="helper-text">Describe your goal to enable task creation.</p>
              )}
            </div>
          </form>
        </Panel>

        <div className="process-panel">
          <h3>How your AI workforce works</h3>
          <p>Your multi-step intelligent research and execution workflow.</p>

          {([
            { n: "01", title: "Planning", desc: "Project Manager decomposes your goal", Icon: Sparkles, color: "#818cf8" },
            { n: "02", title: "Research", desc: "Research Analyst gathers sources", Icon: Sparkles, color: "#60a5fa" },
            { n: "03", title: "Execution", desc: "Software Engineer writes and runs code", Icon: Sparkles, color: "#c4b5fd" },
            { n: "04", title: "Analysis", desc: "Data Analyst produces charts and reports", Icon: Sparkles, color: "#34d399" },
            { n: "05", title: "Review", desc: "Code Reviewer and QA Engineer verify quality", Icon: Sparkles, color: "#fbbf64" },
          ] as const).map(({ n, title, desc, Icon, color }) => (
            <div key={n} className="process-step">
              <span>{n}</span>
              <Icon size={19} style={{ color }} />
              <div>
                <strong>{title}</strong>
                <small>{desc}</small>
              </div>
            </div>
          ))}

          <div className="secure-note">
            <span style={{ color: "#6ee7b7" }}>✓</span>
            Tasks are executed in isolated Docker sandboxes.
          </div>
        </div>
      </div>
    </div>
  );
}
