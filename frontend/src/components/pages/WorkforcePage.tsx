import { useEffect, useState } from "react";
import { api, type AgentRead } from "../../api/client";

const AGENT_DETAILS: Record<string, { label: string; icon: string; color: string; description: string }> = {
  project_manager: { label: "Project Manager", icon: "📋", color: "text-indigo-400", description: "Breaks a goal into tasks and coordinates workflow planning." },
  research_analyst: { label: "Research Analyst", icon: "🔍", color: "text-blue-400", description: "Researches a topic and synthesizes findings." },
  software_engineer: { label: "Software Engineer", icon: "💻", color: "text-purple-400", description: "Implements software tasks in the configured sandbox." },
  data_analyst: { label: "Data Analyst", icon: "📊", color: "text-teal-400", description: "Analyzes project datasets and produces reports." },
  code_reviewer: { label: "Code Reviewer", icon: "🛡️", color: "text-amber-400", description: "Reviews implementation quality and security." },
  qa_engineer: { label: "QA Engineer", icon: "✅", color: "text-emerald-400", description: "Checks task results against acceptance criteria." },
};

interface WorkforcePageProps {
  setPage: (page: string) => void;
}

export default function WorkforcePage({ setPage }: WorkforcePageProps) {
  const [agents, setAgents] = useState<AgentRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    api.listAgents().then(({ items }) => {
      if (!cancelled) setAgents(items);
    }).catch((err: unknown) => {
      if (!cancelled) setError(err instanceof Error ? err.message : "Could not load registered agents.");
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, []);

  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <div className="eyebrow">WORKSPACE</div>
          <h1>AI Workforce</h1>
          <p>Agent registration and model details reported by the backend.</p>
        </div>
      </header>

      {error && <div className="error-message" role="alert">{error}</div>}
      {loading && <p className="text-sm text-slate-400">Loading registered agents…</p>}
      {!loading && !error && agents.length === 0 && (
        <div className="panel p-6">
          <h2 className="font-semibold text-slate-100">No agents are registered</h2>
          <p className="mt-2 text-sm text-slate-400">The backend has no active LLM configuration. Add a provider key and restart the backend to register agents. No provider call is made by this page.</p>
          <button className="primary-btn mt-4" onClick={() => setPage("Settings")}>Review settings</button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
        {agents.map((agent) => {
          const details = AGENT_DETAILS[agent.name];
          const label = details?.label ?? agent.name.replaceAll("_", " ");
          return (
            <article key={agent.name} className="panel p-5">
              <div className="mb-3 flex items-center gap-3">
                <div className={`flex h-10 w-10 items-center justify-center rounded-xl bg-slate-800 ${details?.color ?? "text-slate-300"}`} aria-hidden="true">{details?.icon ?? "🤖"}</div>
                <div className="min-w-0">
                  <h2 className="truncate font-semibold text-slate-100">{label}</h2>
                  <span className="text-xs capitalize text-emerald-400">{agent.status}</span>
                </div>
              </div>
              <p className="mb-4 min-h-10 text-sm text-slate-400">{details?.description ?? "Registered backend agent."}</p>
              <div className="rounded-xl border border-slate-700 bg-slate-800/50 p-3">
                <div className="text-[10px] font-bold uppercase tracking-wide text-slate-400">Configured model</div>
                <div className="mt-1 truncate text-sm text-slate-200">{agent.model}</div>
              </div>
              <button className="secondary-btn mt-4 w-full" onClick={() => setPage(`Generate Task:${agent.name}`)}>Assign task</button>
            </article>
          );
        })}
      </div>
    </div>
  );
}
