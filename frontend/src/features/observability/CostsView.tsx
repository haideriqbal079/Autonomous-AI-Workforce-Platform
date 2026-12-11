import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type CostBreakdown, type CostSummary } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";

function formatUsd(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 4,
    maximumFractionDigits: 4,
  }).format(value);
}

export default function CostsView({ onBack }: { onBack: () => void }) {
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setSummary(await api.getCosts());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load costs");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Cost Dashboard</h1>
          <p className="text-slate-400">
            LLM token usage and cost accounting per workflow, agent, and model.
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

      {/* Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <StatCard
          title="Total Cost"
          value={formatUsd(summary?.cost_usd ?? 0)}
          subtitle={summary ? `${summary.unpriced_calls} unpriced call(s)` : "Loading…"}
          color="bg-indigo-500/10 text-indigo-400 border border-indigo-500/20"
        />
        <StatCard
          title="LLM Calls"
          value={summary?.calls ?? 0}
          subtitle="Total API calls"
          color="bg-blue-500/10 text-blue-400 border border-blue-500/20"
        />
        <StatCard
          title="Tokens"
          value={formatNumber(summary?.total_tokens ?? 0)}
          subtitle="Prompt + completion"
          color="bg-purple-500/10 text-purple-400 border border-purple-500/20"
        />
        <StatCard
          title="Unpriced"
          value={summary?.unpriced_calls ?? 0}
          subtitle="No pricing configured"
          color="bg-slate-500/10 text-slate-400 border border-slate-500/20"
        />
      </div>

      {loading ? (
        <div className="h-96 flex items-center justify-center text-slate-500">
          Loading costs…
        </div>
      ) : summary ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* By Model */}
          <Card>
            <div className="p-6">
              <h3 className="font-semibold text-slate-100 mb-4">Cost by Model</h3>
              <BreakdownTable rows={summary.by_model} linkWorkflows={false} />
            </div>
          </Card>

          {/* By Agent */}
          <Card>
            <div className="p-6">
              <h3 className="font-semibold text-slate-100 mb-4">Cost by Agent</h3>
              <BreakdownTable rows={summary.by_agent} linkWorkflows={false} />
            </div>
          </Card>

          {/* By Workflow */}
          <Card>
            <div className="p-6">
              <h3 className="font-semibold text-slate-100 mb-4">Cost by Workflow</h3>
              <BreakdownTable rows={summary.by_workflow} linkWorkflows />
            </div>
          </Card>
        </div>
      ) : null}
    </div>
  );
}

function StatCard({ title, value, subtitle, color }: { title: string; value: string | number; subtitle: string; color: string }) {
  const colorText = color.match(/text-([\w-]+)/)?.[1] || "text-slate-400";
  return (
    <div className={cn("p-4 rounded-2xl border", color)}>
      <p className={`text-xs font-semibold uppercase tracking-tighter ${colorText}`}>{title}</p>
      <div className="flex items-baseline gap-1 mt-1">
        <span className="text-2xl font-bold text-slate-50">{value}</span>
      </div>
      <p className="text-[10px] text-slate-500 mt-1">{subtitle}</p>
    </div>
  );
}

function BreakdownTable({ rows, linkWorkflows }: { rows: CostBreakdown[]; linkWorkflows?: boolean }) {
  if (rows.length === 0) {
    return (
      <div className="text-center py-4 text-slate-500 text-sm">
        No data yet.
      </div>
    );
  }
  return (
    <table className="w-full text-sm">
      <thead>
        <tr>
          <th className="text-left text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">
            {linkWorkflows ? "Workflow" : "Model / Agent"}
          </th>
          <th className="text-right text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">Calls</th>
          <th className="text-right text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">Tokens</th>
          <th className="text-right text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">Cost</th>
          <th className="text-right text-[10px] font-bold text-slate-500 uppercase tracking-tighter pb-3">Unpriced</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-800">
        {rows.map((row) => (
          <tr key={row.key}>
            <td className="py-3">
              {linkWorkflows ? (
                <Link
                  to={`/workflows/${row.key}`}
                  className="text-sm text-indigo-400 hover:text-indigo-300 truncate max-w-[120px] block"
                >
                  {row.label ?? row.key}
                </Link>
              ) : (
                <span className="text-sm text-slate-300 truncate max-w-[120px] block">{row.key}</span>
              )}
            </td>
            <td className="text-right py-3 text-sm text-slate-400">{row.calls}</td>
            <td className="text-right py-3 text-sm text-slate-400">{formatNumber(row.total_tokens)}</td>
            <td className="text-right py-3 text-sm text-slate-400">{formatUsd(row.cost_usd)}</td>
            <td className="text-right py-3 text-sm text-amber-400">{row.unpriced_calls}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}