import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type AuditEventList } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { truncateAddress } from "../../lib/utils";

export default function AuditView({ onBack }: { onBack: () => void }) {
  const [events, setEvents] = useState<AuditEventList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState({
    actor: "",
    event_type: "",
    workflow_id: "",
  });
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setEvents(
        await api.listAuditEvents({
          actor: filters.actor.trim() || undefined,
          event_type: filters.event_type.trim() || undefined,
          workflow_id: filters.workflow_id.trim() || undefined,
          limit: 200,
        })
      );
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit events");
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Audit Log</h1>
          <p className="text-slate-400">
            Append-only platform events. Workflow-scoped events are limited to workflows you can read.
          </p>
        </div>
        <Button onClick={onBack} variant="outline" size="sm">
          ← Back
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Filters */}
      <Card>
        <div className="p-6">
          <h3 className="font-semibold text-slate-100 mb-4">Filter Events</h3>
          <form onSubmit={(e) => { e.preventDefault(); void refresh(); }} className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Actor
              </label>
              <input
                value={filters.actor}
                onChange={(e) => setFilters({ ...filters, actor: e.target.value })}
                placeholder="user:… / agent:…"
                className="px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Event Type
              </label>
              <input
                value={filters.event_type}
                onChange={(e) => setFilters({ ...filters, event_type: e.target.value })}
                placeholder="plan_created, task_completed, …"
                className="px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Workflow ID
              </label>
              <input
                value={filters.workflow_id}
                onChange={(e) => setFilters({ ...filters, workflow_id: e.target.value })}
                placeholder="Workflow id"
                className="px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                &nbsp;
              </label>
              <div className="flex gap-2">
                <Button type="submit" variant="gradient-primary" size="sm">
                  Apply Filters
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setFilters({ actor: "", event_type: "", workflow_id: "" });
                    void refresh();
                  }}
                >
                  Clear
                </Button>
              </div>
            </div>
          </form>
        </div>
      </Card>

      {/* Events List */}
      <Card>
        <div className="p-6 border-b border-slate-800">
          <h3 className="font-semibold text-slate-100">Events</h3>
        </div>
        <div className="p-6">
          {loading ? (
            <div className="h-64 flex items-center justify-center text-slate-500">
              Loading events…
            </div>
          ) : events === null ? (
            <div className="h-64 flex items-center justify-center text-slate-500">
              Error loading events
            </div>
          ) : events.total === 0 ? (
            <div className="text-center py-10">
              <div className="w-12 h-12 rounded-xl bg-slate-800 border border-slate-700 flex items-center justify-center text-2xl mx-auto mb-4">
                📭
              </div>
              <h4 className="font-semibold text-slate-200">No matching events</h4>
              <p className="text-slate-500 text-sm">Try adjusting your filters.</p>
            </div>
          ) : (
            <div className="space-y-2 max-h-[500px] overflow-y-auto pr-2">
              {events.items.map((event) => (
                <div key={event.id} className="flex items-start gap-3 p-3 rounded-xl bg-slate-800/50 border border-transparent hover:border-slate-600 transition-colors">
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold" style={{ backgroundColor: "rgba(99, 102, 241, 0.2)", color: "var(--color-indigo-400)" }}>
                    {event.event_type.charAt(0).toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-400 uppercase tracking-tighter">
                        {event.event_type.replace(/_/g, " ")}
                      </span>
                      <span className="text-[10px] text-slate-600">{event.created_at.slice(11, 19)}</span>
                    </div>
                    <div className="text-sm text-slate-300 mt-0.5">
                      <span className="font-medium">{event.actor}</span>
                      {event.workflow_id && (
                        <>
                          <span className="text-slate-600"> • </span>
                          <Link to={`/workflows/${event.workflow_id}`} className="text-indigo-400 hover:text-indigo-300">
                            {truncateAddress(event.workflow_id)}
                          </Link>
                        </>
                      )}
                    </div>
                    {event.trace_id && (
                      <div className="text-xs text-slate-500 mt-1">
                        Trace: <code className="text-indigo-300">{truncateAddress(event.trace_id)}</code>
                      </div>
                    )}
                    {Object.keys(event.payload).length > 0 && (
                      <div className="mt-2 pt-2 border-t border-slate-800">
                        <pre className="text-xs text-slate-400 bg-slate-900/50 p-2 rounded-lg overflow-x-auto max-h-32">
                          {JSON.stringify(event.payload, null, 2)}
                        </pre>
                      </div>
                    )}
                  </div>
                </div>
              ))}
              <div className="border-t border-slate-800 pt-3 text-right">
                <span className="text-xs text-slate-500">{events.total} total event(s)</span>
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}