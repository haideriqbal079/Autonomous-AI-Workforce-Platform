import { useCallback, useEffect, useState } from "react";
import { Zap, Monitor, Globe, Activity, FileCode, ArrowUpRight, X } from "lucide-react";
import { api, type HealthResponse } from "../../api/client";

const MCP_TOOLS = [
  {
    name: "web-search",
    label: "Web Search",
    icon: Globe,
    category: "Research",
    desc: "Search the web for information, sources, and citations. Used by the Research Analyst agent.",
    status: "available",
  },
  {
    name: "filesystem",
    label: "Filesystem",
    icon: FileCode,
    category: "Code",
    desc: "Read and write files within the project workspace. Used by the Software Engineer agent.",
    status: "available",
  },
  {
    name: "sandbox",
    label: "Sandbox Execution",
    icon: Monitor,
    category: "Execution",
    desc: "Run commands in an isolated Docker sandbox with no network access. Used by Software Engineer and QA Engineer.",
    status: "available",
  },
  {
    name: "db-readonly",
    label: "Database (Read-Only)",
    icon: Activity,
    category: "Data",
    desc: "List tables and sample data from connected databases. Used by the Data Analyst agent.",
    status: "available",
  },
];

export default function MCPToolsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await api.health();
      setHealth(data);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system health");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ INTEGRATIONS
          </div>
          <h1>MCP Tools</h1>
          <p>Available Model Context Protocol tools and integrations based on backend capabilities.</p>
        </div>
        <div className="heading-buttons">
          <button
            className="secondary-btn"
            onClick={() => void load()}
          >
            <ArrowUpRight size={15} />
            Refresh
          </button>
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

      {/* System Health */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">System Health</h3>
            <p>Backend service and dependency status.</p>
          </div>
        </div>
        <div className="p-4">
          {health ? (
            <div className="flex items-center gap-4 text-sm">
              <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border ${health.status === "ok" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : "bg-red-500/10 text-red-400 border-red-500/30"}`}>
                {health.status}
              </span>
              <span className="text-slate-500">{health.environment}</span>
              <span className="text-slate-500">v{health.version}</span>
              <span className="text-slate-500">{health.dependencies.length} dependencies</span>
            </div>
          ) : (
            <div className="text-slate-500 text-sm">Loading health status…</div>
          )}
        </div>
      </div>

      {/* MCP Tools */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Available Tools</h3>
            <p>MCP servers and integrations available to agents.</p>
          </div>
        </div>
        <div className="p-4">
          <div className="mcp-grid">
            {MCP_TOOLS.map((tool) => (
              <div key={tool.name} className="mcp-card">
                <div className="mcp-card-header">
                  <div
                    className="mcp-icon"
                    style={{
                      background: "rgba(99, 102, 241, 0.15)",
                      color: "#818cf8",
                    }}
                  >
                    <tool.icon size={18} />
                  </div>
                  <span className={`text-[10px] font-bold uppercase tracking-tighter px-2 py-1 rounded border ${tool.status === "available" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" : "bg-red-500/10 text-red-400 border-red-500/20"}`}>
                    {tool.status}
                  </span>
                </div>
                <h3>{tool.label}</h3>
                <p className="text-slate-500 text-xs">{tool.desc}</p>
                <div className="mt-3 flex items-center gap-2">
                  <span className="text-[10px] font-bold text-slate-500 uppercase tracking-tighter">{tool.category}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* How Tools Are Used */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">How Agents Use Tools</h3>
            <p>Each agent has an allowlist of tools it can invoke.</p>
          </div>
        </div>
        <div className="p-4 space-y-4">
          {[
            {
              agent: "Research Analyst",
              tools: "web-search",
              desc: "Searches the web, gathers sources, and synthesizes research with citations.",
            },
            {
              agent: "Software Engineer",
              tools: "filesystem, sandbox",
              desc: "Reads and writes project files, executes code in a secure Docker sandbox.",
            },
            {
              agent: "Data Analyst",
              tools: "sandbox, db-readonly",
              desc: "Analyzes datasets with pandas, queries databases (read-only), produces charts.",
            },
            {
              agent: "Code Reviewer",
              tools: "none",
              desc: "Performs static text review only; no tool execution.",
            },
            {
              agent: "QA Engineer",
              tools: "sandbox",
              desc: "Runs test commands in the sandbox and captures evidence.",
            },
          ].map((item) => (
            <div key={item.agent} className="flex items-start gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]">
              <div className="w-8 h-8 rounded-lg flex items-center justify-center text-indigo-400 bg-indigo-500/10 border border-indigo-500/20">
                <Zap size={16} />
              </div>
              <div className="flex-1 min-w-0">
                <div className="font-medium text-sm text-slate-200">{item.agent}</div>
                <div className="text-xs text-slate-500">{item.desc}</div>
                <div className="text-[10px] font-bold text-indigo-400 mt-1">{item.tools}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
