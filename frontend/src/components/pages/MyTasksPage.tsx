import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, ListTodo, RefreshCw, Search } from "lucide-react";
import { api, type WorkflowListResponse } from "../../api";
import { statusLabel } from "../../lib/utils";

interface MyTasksPageProps {
  setPage: (page: string) => void;
  projectId?: string;
}

const STATUS_STYLES: Record<string, string> = {
  planning: "border-violet-400/25 bg-violet-400/10 text-violet-300",
  running: "border-sky-400/25 bg-sky-400/10 text-sky-300",
  waiting_approval: "border-amber-400/25 bg-amber-400/10 text-amber-300",
  completed: "border-emerald-400/25 bg-emerald-400/10 text-emerald-300",
  failed: "border-rose-400/25 bg-rose-400/10 text-rose-300",
  cancelled: "border-slate-500/25 bg-slate-500/10 text-slate-400",
};

export default function MyTasksPage({ setPage, projectId }: MyTasksPageProps) {
  const [data, setData] = useState<WorkflowListResponse | null>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async (quiet = false) => {
    if (!quiet) {
      setLoading(true);
      setError("");
    }
    try {
      const query = new URLSearchParams({ limit: "100" });
      if (projectId) query.set("project_id", projectId);
      setData(await api<WorkflowListResponse>(`/api/workflows?${query.toString()}`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your tasks.");
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load]);
  // The worker updates workflow status asynchronously after submission. Keep
  // the list synchronized so a newly created row does not stay "Planning"
  // after the worker has already moved it to running, failed, or completed.
  useEffect(() => {
    const interval = window.setInterval(() => { void load(true); }, 5000);
    return () => window.clearInterval(interval);
  }, [load]);

  const tasks = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();
    return (data?.items ?? []).filter((item) => {
      const matchesSearch = !normalizedSearch || item.goal.toLowerCase().includes(normalizedSearch);
      const matchesStatus = status === "all" || item.status === status;
      return matchesSearch && matchesStatus;
    });
  }, [data, search, status]);

  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <div className="eyebrow">WORKSPACE</div>
          <h1>{projectId ? "Project Tasks" : "My Tasks"}</h1>
          <p>Open a task to follow its plan, live progress, approvals, and delivered files.</p>
        </div>
        <button className="secondary-btn" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
          Refresh
        </button>
      </header>

      <section className="panel">
        <div className="flex flex-col gap-3 border-b border-[#283650] p-4 sm:flex-row sm:items-center">
          <label className="relative flex-1">
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              className="w-full rounded-lg border border-[#283650] bg-[#10192b] py-2.5 pl-9 pr-3 text-sm text-slate-100 outline-none placeholder:text-slate-600 focus:border-indigo-500"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search tasks by prompt…"
              aria-label="Search tasks by prompt"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-400">
            Status
            <select
              className="rounded-lg border border-[#283650] bg-[#10192b] px-3 py-2.5 text-sm text-slate-200 outline-none focus:border-indigo-500"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
              aria-label="Filter tasks by status"
            >
              <option value="all">All statuses</option>
              <option value="planning">Planning</option>
              <option value="running">Running</option>
              <option value="waiting_approval">Waiting for approval</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </label>
        </div>

        {error && <div className="m-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300" role="alert">{error}</div>}

        {loading && !data ? (
          <div className="flex min-h-48 items-center justify-center gap-2 text-sm text-slate-400">
            <RefreshCw size={16} className="animate-spin" /> Loading tasks…
          </div>
        ) : tasks.length === 0 ? (
          <div className="flex min-h-64 flex-col items-center justify-center px-6 text-center">
            <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl border border-[#283650] bg-[#141d31] text-indigo-300"><ListTodo size={22} /></span>
            <h2 className="font-semibold text-slate-100">{error ? "Tasks could not be loaded" : data?.items.length ? "No matching tasks" : "No tasks yet"}</h2>
            <p className="mt-2 max-w-md text-sm text-slate-500">
              {error ? "Refresh the list after the connection is restored." : data?.items.length ? "Try a different search or status filter." : "When you submit a task, it will appear here so you can reopen its live execution view."}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-[#283650]">
            {tasks.map((task) => (
              <button
                key={task.id}
                type="button"
                className="group flex w-full items-center gap-4 px-4 py-4 text-left transition-colors hover:bg-white/[0.025] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-400 sm:px-5"
                onClick={() => setPage(`Workflow:${task.id}`)}
              >
                <span className="hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-indigo-400/20 bg-indigo-500/10 text-indigo-300 sm:flex"><ListTodo size={18} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block line-clamp-2 font-medium text-slate-100">{task.goal}</span>
                  <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                    <span>Created {new Date(task.created_at).toLocaleString()}</span>
                    <span className="font-mono">{task.id.slice(0, 8)}</span>
                  </span>
                </span>
                <span className={`shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium ${STATUS_STYLES[task.status] ?? STATUS_STYLES.planning}`}>
                  {statusLabel(task.status)}
                </span>
                <ArrowRight size={16} className="shrink-0 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-indigo-300" />
              </button>
            ))}
          </div>
        )}

        {data && <div className="border-t border-[#283650] px-4 py-3 text-xs text-slate-500">Showing {tasks.length} of {data.total} task{data.total === 1 ? "" : "s"}</div>}
      </section>
    </div>
  );
}
