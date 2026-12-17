import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  FileCode2,
  Globe2,
  LoaderCircle,
  RefreshCw,
  Server,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { api, type HealthResponse, type McpInventory, type ReadinessResponse } from "../../api/client";

const SERVER_DETAILS: Record<string, { icon: typeof Globe2; title: string; description: string }> = {
  "web-search": {
    icon: Globe2,
    title: "Web Search",
    description: "Research search and bounded article retrieval.",
  },
  filesystem: {
    icon: FileCode2,
    title: "Workspace Files",
    description: "Scoped file access inside the configured workspace.",
  },
  "db-readonly": {
    icon: Activity,
    title: "Analytics Database",
    description: "Read-only access to the local analytics database.",
  },
  "sandbox-exec": {
    icon: Terminal,
    title: "Execution Sandbox",
    description: "Built-in isolated execution for code and QA tasks.",
  },
};

const AGENT_LABELS: Record<string, string> = {
  project_manager: "Project Manager",
  research_analyst: "Research Analyst",
  software_engineer: "Software Engineer",
  code_reviewer: "Code Reviewer",
  qa_engineer: "QA Engineer",
  data_analyst: "Data Analyst",
};

function describeError(error: unknown): string {
  if (error instanceof Error) {
    if (/authentication required|invalid access token|access token has expired/i.test(error.message)) {
      return "Your session has expired. Sign in again to load the protected MCP inventory.";
    }
    return error.message;
  }
  return "The request could not be completed.";
}

function StatusPill({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
      ok
        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
        : "border-rose-500/30 bg-rose-500/10 text-rose-300"
    }`}>
      {ok ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
      {label}
    </span>
  );
}

export default function MCPToolsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [inventory, setInventory] = useState<McpInventory | null>(null);
  const [healthError, setHealthError] = useState("");
  const [inventoryError, setInventoryError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setHealthError("");
    setInventoryError("");

    // Keep each panel useful if another endpoint is unavailable. In particular,
    // MCP auth failures must not leave the public health panel spinning forever.
    const [healthResult, readinessResult, inventoryResult] = await Promise.allSettled([
      api.health(),
      api.readiness(),
      api.mcpInventory(),
    ]);

    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    else {
      setHealth(null);
      setHealthError(describeError(healthResult.reason));
    }

    if (readinessResult.status === "fulfilled") setReadiness(readinessResult.value);
    else setReadiness(null);

    if (inventoryResult.status === "fulfilled") setInventory(inventoryResult.value);
    else {
      setInventory(null);
      setInventoryError(describeError(inventoryResult.reason));
    }

    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  const dependencies = Object.entries(readiness?.checks ?? {});
  const dependencyCount = dependencies.length;
  const healthyDependencies = dependencies.filter(([, check]) => check.ok).length;
  const servers = inventory?.servers ?? [];
  const enabledServers = servers.filter((server) => server.enabled).length;
  const toolAssignments = servers.flatMap((server) =>
    (server.tools ?? []).map((tool) => ({ server: server.name, serverEnabled: server.enabled, ...tool })),
  );

  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <div className="eyebrow">INTEGRATIONS · PLATFORM</div>
          <h1>MCP Tools</h1>
          <p>See which tool servers are configured and which agents are allowed to use them.</p>
        </div>
        <div className="heading-buttons">
          <button className="secondary-btn" onClick={() => void load()} disabled={loading}>
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            {loading ? "Refreshing" : "Refresh"}
          </button>
        </div>
      </header>

      {inventoryError && (
        <div className="error-message flex items-center gap-2" role="alert">
          <AlertCircle size={16} />
          <span>{inventoryError}</span>
        </div>
      )}

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Integration overview">
        <div className="stat-card">
          <Activity size={18} />
          <span>Backend API</span>
          <strong>{health ? health.status === "ok" ? "Online" : health.status : loading ? "Checking" : "Unavailable"}</strong>
        </div>
        <div className="stat-card">
          <Server size={18} />
          <span>MCP availability</span>
          <strong>{inventory ? inventory.enabled ? "Enabled" : "Disabled" : loading ? "Checking" : "Unavailable"}</strong>
        </div>
        <div className="stat-card">
          <Globe2 size={18} />
          <span>Configured servers</span>
          <strong>{inventory ? `${enabledServers} of ${servers.length} enabled` : loading ? "Checking" : "Unavailable"}</strong>
        </div>
        <div className="stat-card">
          <ShieldCheck size={18} />
          <span>Dependencies</span>
          <strong>{readiness ? `${healthyDependencies} of ${dependencyCount} ready` : loading ? "Checking" : "Unavailable"}</strong>
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2 className="font-semibold text-slate-100">Configured servers</h2>
            <p>Expand a server to inspect its persisted tool allowlist and risk policy.</p>
          </div>
          {inventory && <span className="text-xs text-slate-500">{servers.length} configured entries</span>}
        </div>
        <div className="p-4">
          {loading && !inventory && !inventoryError ? (
            <div className="flex items-center gap-2 py-8 text-sm text-slate-400">
              <LoaderCircle size={16} className="animate-spin" /> Loading server configuration…
            </div>
          ) : inventoryError ? (
            <div className="rounded-xl border border-rose-500/20 bg-rose-500/5 p-5 text-sm text-slate-300">
              <p className="font-medium text-rose-300">Could not load MCP configuration</p>
              <p className="mt-1">{inventoryError}</p>
              <p className="mt-2 text-xs text-slate-500">The MCP inventory requires a valid signed-in session. Refresh after signing in.</p>
            </div>
          ) : servers.length === 0 ? (
            <p className="py-6 text-sm text-slate-400">No MCP servers are configured for this backend.</p>
          ) : (
            <div className="grid gap-3 lg:grid-cols-2">
              {servers.map((server) => {
                const details = SERVER_DETAILS[server.name] ?? {
                  icon: Server,
                  title: server.name,
                  description: "Custom backend-configured MCP server.",
                };
                const ServerIcon = details.icon;
                return (
                  <details key={server.name} className="group rounded-xl border border-[#283650] bg-[#141d31]">
                    <summary className="flex cursor-pointer list-none items-center gap-3 p-4 [&::-webkit-details-marker]:hidden">
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-indigo-400/20 bg-indigo-500/10 text-indigo-300">
                        <ServerIcon size={18} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold text-slate-100">{details.title}</span>
                        <span className="mt-0.5 block text-xs text-slate-400">{details.description}</span>
                      </span>
                      <span className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                        server.enabled
                          ? "border-sky-400/20 bg-sky-400/10 text-sky-300"
                          : "border-slate-600 bg-slate-700/30 text-slate-400"
                      }`}>
                        {server.status}
                      </span>
                      <ChevronDown size={16} className="text-slate-500 transition-transform group-open:rotate-180" />
                    </summary>
                    <div className="border-t border-[#283650] px-4 py-3">
                      <div className="mb-3 flex items-center justify-between text-xs text-slate-500">
                        <span>{(server.tools ?? []).length} allowlisted tool{(server.tools ?? []).length === 1 ? "" : "s"}</span>
                        <span>Configuration status only · not a live process probe</span>
                      </div>
                      {(server.tools ?? []).length ? (
                        <div className="space-y-2">
                          {(server.tools ?? []).map((tool) => (
                            <div key={`${server.name}/${tool.name}`} className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-950/40 px-3 py-2">
                              <code className="mr-auto text-xs text-indigo-200">{tool.name}</code>
                              <span className="rounded border border-slate-700 px-2 py-0.5 text-[10px] text-slate-300">
                                {tool.risk_class.replaceAll("_", " ")}
                              </span>
                              <span className="w-full text-[11px] text-slate-500">
                                Agents: {tool.allowed_agents.length
                                  ? tool.allowed_agents.map((agent) => AGENT_LABELS[agent] ?? agent.replaceAll("_", " ")).join(", ")
                                  : "none"}
                              </span>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-slate-500">No tools from this server are currently allowlisted for agents.</p>
                      )}
                    </div>
                  </details>
                );
              })}
            </div>
          )}
          <p className="mt-4 text-[11px] text-slate-500">“Configured” means the backend has a launch configuration. This page does not start servers or claim that a configured process is healthy.</p>
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2 className="font-semibold text-slate-100">Agent access</h2>
            <p>Access below is read from the backend tool allowlist, not inferred from agent descriptions.</p>
          </div>
        </div>
        <div className="p-4">
          {toolAssignments.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="border-b border-[#283650] text-xs uppercase tracking-wide text-slate-500">
                  <tr><th className="pb-3 pr-4">Tool</th><th className="pb-3 pr-4">Server</th><th className="pb-3 pr-4">Allowed agent</th><th className="pb-3 pr-4">Policy</th><th className="pb-3">Server state</th></tr>
                </thead>
                <tbody className="divide-y divide-[#283650]">
                  {toolAssignments.flatMap((entry) => (entry.allowed_agents.length ? entry.allowed_agents : [""]).map((agent) => (
                    <tr key={`${entry.server}/${entry.name}/${agent || "none"}`}>
                      <td className="py-3 pr-4 font-mono text-xs text-indigo-200">{entry.name}</td>
                      <td className="py-3 pr-4 text-slate-300">{entry.server}</td>
                      <td className="py-3 pr-4 text-slate-300">{agent ? AGENT_LABELS[agent] ?? agent : "Not assigned"}</td>
                      <td className="py-3 pr-4 text-slate-400">{entry.risk_class.replaceAll("_", " ")}</td>
                      <td className={entry.serverEnabled ? "py-3 text-emerald-300" : "py-3 text-slate-500"}>{entry.serverEnabled ? "Enabled" : "Disabled"}</td>
                    </tr>
                  ))) }
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-slate-500">Agent access details are unavailable until the MCP inventory loads.</p>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2 className="font-semibold text-slate-100">System health</h2>
            <p>API liveness and dependency readiness are reported independently.</p>
          </div>
          {health && <StatusPill ok={health.status === "ok"} label={health.status === "ok" ? "API online" : health.status} />}
        </div>
        <div className="divide-y divide-[#283650] px-4">
          {healthError && <p className="py-3 text-sm text-rose-300">{healthError}</p>}
          {dependencies.map(([name, check]) => (
            <div key={name} className="flex items-center justify-between gap-4 py-3">
              <div>
                <strong className="text-sm capitalize text-slate-200">{name}</strong>
                {check.detail && <p className="mt-0.5 text-xs text-slate-500">{check.detail}</p>}
              </div>
              <StatusPill ok={check.ok} label={check.ok ? "Ready" : "Unavailable"} />
            </div>
          ))}
          {readiness && dependencyCount === 0 && <p className="py-3 text-sm text-slate-500">No dependency checks were returned.</p>}
          {!readiness && !healthError && loading && <p className="py-3 text-sm text-slate-500">Checking dependencies…</p>}
          {!readiness && !loading && <p className="py-3 text-sm text-slate-500">Dependency readiness could not be loaded.</p>}
        </div>
      </section>
    </div>
  );
}
