import { useCallback, useEffect, useState } from "react";
import { RefreshCw, X } from "lucide-react";
import { api, type AuditEventList, type AuditEventRead } from "../../api";

export default function AuditPage() {
  const [events, setEvents] = useState<AuditEventRead[]>([]);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState({ actor: "", event_type: "", workflow_id: "" });

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (filters.actor.trim()) params.set("actor", filters.actor.trim());
      if (filters.event_type.trim()) params.set("event_type", filters.event_type.trim());
      if (filters.workflow_id.trim()) params.set("workflow_id", filters.workflow_id.trim());
      params.set("limit", "200");
      const data = await api<AuditEventList>(`/api/audit?${params.toString()}`);
      setEvents(data.items || []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit events");
    }
  }, [filters]);

  useEffect(() => { void load(); }, [load]);

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ OBSERVABILITY
          </div>
          <h1>Audit Log</h1>
          <p>Append-only platform events. Workflow-scoped events are limited to workflows you can read.</p>
        </div>
        <div className="heading-buttons">
          <button
            className="secondary-btn"
            onClick={() => void load()}
          >
            <RefreshCw size={15} />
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

      {/* Filters */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Filter Events</h3>
          </div>
        </div>
        <div className="p-4">
          <form onSubmit={(e) => { e.preventDefault(); void load(); }} className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Actor</label>
              <input
                value={filters.actor}
                onChange={(e) => setFilters({ ...filters, actor: e.target.value })}
                placeholder="user:… / agent:…"
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Event Type</label>
              <input
                value={filters.event_type}
                onChange={(e) => setFilters({ ...filters, event_type: e.target.value })}
                placeholder="plan_created, task_completed, …"
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Workflow ID</label>
              <input
                value={filters.workflow_id}
                onChange={(e) => setFilters({ ...filters, workflow_id: e.target.value })}
                placeholder="Workflow id"
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">&nbsp;</label>
              <div className="flex gap-2">
                <button type="submit" className="primary-btn">Apply Filters</button>
                <button type="button" className="secondary-btn" onClick={() => { setFilters({ actor: "", event_type: "", workflow_id: "" }); void load(); }}>Clear</button>
              </div>
            </div>
          </form>
        </div>
      </div>

      {/* Events List */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Events</h3>
          </div>
        </div>
        <div className="p-4">
          {events.length === 0 ? (
            <div className="text-center py-10">
              <div className="w-12 h-12 rounded-xl bg-[#141d31] border border-[#283650] flex items-center justify-center text-2xl mx-auto mb-4">
                📭
              </div>
              <h4 className="font-semibold text-slate-200">No matching events</h4>
              <p className="text-slate-500 text-sm">Try adjusting your filters.</p>
            </div>
          ) : (
            <div className="space-y-2 max-h-[500px] overflow-y-auto pr-2">
              {events.map((event) => (
                <div key={event.id} className="flex items-start gap-3 p-3 rounded-xl bg-[#141d31] border border-transparent hover:border-[#53618a] transition-colors">
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold" style={{ backgroundColor: "rgba(99, 102, 241, 0.2)", color: "var(--color-indigo-400)" }}>
                    {event.event_type.charAt(0).toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-400 uppercase tracking-tighter">{event.event_type.replace(/_/g, " ")}</span>
                      <span className="text-[10px] text-slate-600">{event.created_at.slice(11, 19)}</span>
                    </div>
                    <div className="text-sm text-slate-300 mt-0.5">
                      <span className="font-medium">{event.actor}</span>
                      {event.workflow_id && (
                        <>
                          <span className="text-slate-600"> • </span>
                          <span className="text-indigo-400 hover:text-indigo-300">{event.workflow_id.slice(0, 8)}…</span>
                        </>
                      )}
                    </div>
                    {event.trace_id && (
                      <div className="text-xs text-slate-500 mt-1">
                        Trace: <code className="text-indigo-300">{event.trace_id.slice(0, 16)}…</code>
                      </div>
                    )}
                    {Object.keys(event.payload).length > 0 && (
                      <div className="mt-2 pt-2 border-t border-[#283650]">
                        <pre className="text-xs text-slate-400 bg-[#0b1020]/50 p-2 rounded-lg overflow-x-auto max-h-32">{JSON.stringify(event.payload, null, 2)}</pre>
                      </div>
                    )}
                  </div>
                </div>
              ))}
              <div className="border-t border-[#283650] pt-3 text-right">
                <span className="text-xs text-slate-500">{events.length} event(s)</span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
