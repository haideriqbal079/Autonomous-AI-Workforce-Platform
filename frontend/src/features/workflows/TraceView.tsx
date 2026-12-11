import { useCallback, useEffect, useState } from "react";
import type { ReactElement } from "react";
import { useParams } from "react-router-dom";
import { api, type WorkflowTrace } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Badge } from "../../components/ui/Badge";
import { truncateAddress, formatRelativeTime } from "../../lib/utils";

interface TraceViewProps {
  onBack: () => void;
}

export default function TraceView({ onBack }: TraceViewProps) {
  const { id: workflowId } = useParams<{ id: string }>();
  const [trace, setTrace] = useState<WorkflowTrace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<"llm" | "tools" | "audit">("llm");

  const refresh = useCallback(async () => {
    if (!workflowId) return;
    setError(null);
    try {
      setTrace(await api.getWorkflowTrace(workflowId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load trace");
    }
  }, [workflowId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (!trace) {
    return (
      <div className="flex flex-col items-center justify-center h-[500px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading trace…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Workflow Trace</h1>
          <p className="text-slate-400 text-sm">
            Every LLM call, tool call, and audit event for this workflow — linked by
            <code className="text-indigo-400">{truncateAddress(trace.trace_id)}</code>
          </p>
        </div>
        <Button onClick={onBack} variant="outline" size="sm">
          ← Back to Workflow
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 border-b border-slate-800 mb-6">
        <Button
          variant={tab === "llm" ? "gradient-primary" : "outline"}
          size="sm"
          onClick={() => setTab("llm")}
          fullWidth
        >
          LLM Calls ({trace.llm_calls.length})
        </Button>
        <Button
          variant={tab === "tools" ? "gradient-primary" : "outline"}
          size="sm"
          onClick={() => setTab("tools")}
          fullWidth
        >
          Tool Calls ({trace.tool_calls.length})
        </Button>
        <Button
          variant={tab === "audit" ? "gradient-primary" : "outline"}
          size="sm"
          onClick={() => setTab("audit")}
          fullWidth
        >
          Audit Events ({trace.audit_events.length})
        </Button>
      </div>

      {/* Trace ID banner */}
      <Card className="p-4">
        <div className="flex items-center gap-3 mb-2">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-tighter">
            Trace ID
          </span>
          <code className="flex-1 text-xs text-slate-300 bg-slate-800/50 px-2 py-1 rounded break-all">
            {trace.trace_id}
          </code>
        </div>
        <div className="flex gap-2 text-xs text-slate-500">
          <span>{trace.llm_calls.length} LLM call(s)</span>
          <span>•</span>
          <span>{trace.tool_calls.length} tool call(s)</span>
          <span>•</span>
          <span>{trace.audit_events.length} audit event(s)</span>
        </div>
      </Card>

      {/* Content */}
      <div className="overflow-x-auto">
        {tab === "llm" && (
          <Table
            title="LLM Calls"
            rows={trace.llm_calls}
            renderRow={(row) => (
              <>
                <td className="py-3 text-right text-xs text-slate-400 truncate max-w-[120px] block">
                  {row.provider ?? "—"}
                </td>
                <td className="py-3 text-sm text-slate-300 truncate max-w-[180px] block">
                  {row.model}
                </td>
                <td className="py-3 text-right text-sm text-slate-400">{row.prompt_tokens}</td>
                <td className="py-3 text-right text-sm text-slate-400">{row.completion_tokens}</td>
                <td className="py-3 text-right text-sm text-slate-400">{row.total_tokens}</td>
                <td className="py-3 text-right text-sm">
                  {row.cost_usd != null ? `$${row.cost_usd.toFixed(4)}` : (
                    <span className="text-slate-500">unpriced</span>
                  )}
                </td>
                <td className="py-3 text-sm">
                  <Badge variant={row.status === "success" ? "completed" : "failed"}>
                    {row.status}
                  </Badge>
                </td>
                <td className="py-3 text-right text-xs text-slate-500">{row.latency_ms ?? "—"} ms</td>
                <td className="py-3 text-right text-xs text-slate-500 truncate max-w-[64px] block">
                  {truncateAddress(row.trace_id ?? "")}
                </td>
                {row.error && (
                  <td className="py-3 text-sm text-red-400 truncate max-w-[160px] block">{row.error}</td>
                )}
              </>
            )}
          />
        )}
        {tab === "tools" && (
          <Table
            title="Tool Calls"
            rows={trace.tool_calls}
            renderRow={(row) => (
              <>
                <td className="py-3 text-sm text-slate-300 truncate max-w-[160px] block">{row.tool_name}</td>
                <td className="py-3 text-right text-xs text-slate-400">{row.args_digest ?? "—"}</td>
                <td className="py-3 text-sm">
                  <Badge variant={row.result_status === "success" ? "completed" : "failed"}>
                    {row.result_status}
                  </Badge>
                </td>
                <td className="py-3 text-right text-xs text-slate-500">{row.duration_ms ?? "—"} ms</td>
                <td className="py-3 text-right text-xs text-slate-500 truncate max-w-[64px] block">
                  {truncateAddress(row.trace_id ?? "")}
                </td>
              </>
            )}
          />
        )}
        {tab === "audit" && (
          <Table
            title="Audit Events"
            rows={trace.audit_events}
            renderRow={(row) => (
              <>
                <td className="py-3 text-sm text-slate-300 truncate max-w-[140px] block">{row.event_type}</td>
                <td className="py-3 text-sm text-slate-400 truncate max-w-[140px] block">{row.actor}</td>
                <td className="py-3 text-right text-xs text-slate-500 truncate max-w-[64px] block">
                  {truncateAddress(row.trace_id ?? "")}
                </td>
                <td className="py-3 text-sm text-slate-400">
                  {Object.keys(row.payload).length > 0 ? (
                    <pre className="text-xs text-slate-400 break-all">{JSON.stringify(row.payload)}</pre>
                  ) : (
                    <span className="text-slate-500">—</span>
                  )}
                </td>
                <td className="py-3 text-right text-xs text-slate-500">
                  {formatRelativeTime(row.created_at)}
                </td>
              </>
            )}
          />
        )}
      </div>
    </div>
  );
}

interface TableProps<T> {
  title: string;
  rows: T[];
  renderRow: (row: T) => ReactElement;
}

function Table<T>({ title, rows, renderRow }: TableProps<T>) {
  return (
    <Card>
      <div className="p-6 border-b border-slate-800">
        <h3 className="font-semibold text-slate-100">{title}</h3>
      </div>
      <div className="p-0 overflow-x-auto">
        <table className="w-full text-sm divide-y divide-slate-800">
          <thead>
            <tr className="text-left">
              {rows.length > 0 && (
                <>
                  <th className="text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">
                    Field
                  </th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td className="p-6 text-center text-slate-500">
                  No {title.toLowerCase()} recorded.
                </td>
              </tr>
            ) : (
              rows.map((row, i) => (
                <tr key={i} className="bg-slate-900/30">
                  {renderRow(row)}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
