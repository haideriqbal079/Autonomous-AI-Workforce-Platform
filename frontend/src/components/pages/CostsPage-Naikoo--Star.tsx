import { useCallback, useEffect, useState } from "react";
import { PieChart, Monitor, Activity, Target, ArrowUpRight } from "lucide-react";
import { api, type CostSummary } from "../../api";

const formatUsd = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 4, maximumFractionDigits: 4 }).format(value);
const formatNumber = (value: number) => new Intl.NumberFormat("en-US").format(value);

export default function CostsPage() {
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setSummary(await api<CostSummary>("/api/costs"));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load costs");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ OBSERVABILITY
          </div>
          <h1>Cost Dashboard</h1>
          <p>LLM token usage and cost accounting per workflow, agent, and model.</p>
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
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
      )}

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-top">
            <span>Total Cost</span>
            <div className="stat-icon blue"><PieChart size={19} /></div>
          </div>
          <strong className="stat-value">{formatUsd(summary?.cost_usd ?? 0)}</strong>
          <small className="stat-note">{summary ? `${summary.unpriced_calls} unpriced call(s)` : "Loading…"}</small>
        </div>
        <div className="stat-card">
          <div className="stat-top">
            <span>LLM Calls</span>
            <div className="stat-icon blue"><Monitor size={19} /></div>
          </div>
          <strong className="stat-value">{summary?.calls ?? 0}</strong>
          <small className="stat-note">Total API calls</small>
        </div>
        <div className="stat-card">
          <div className="stat-top">
            <span>Tokens</span>
            <div className="stat-icon purple"><Activity size={19} /></div>
          </div>
          <strong className="stat-value">{formatNumber(summary?.total_tokens ?? 0)}</strong>
          <small className="stat-note">Prompt + completion</small>
        </div>
        <div className="stat-card">
          <div className="stat-top">
            <span>Unpriced</span>
            <div className="stat-icon green"><Target size={19} /></div>
          </div>
          <strong className="stat-value">{summary?.unpriced_calls ?? 0}</strong>
          <small className="stat-note">No pricing configured</small>
        </div>
      </div>

      {summary && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="panel">
            <div className="panel-heading"><div><h3 className="font-semibold text-slate-100">Cost by Model</h3></div></div>
            <div className="p-4">
              <table className="w-full text-sm divide-y divide-[#283650]">
                <thead>
                  <tr>
                    <th className="text-left text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Model</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Calls</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_model.map((row) => (
                    <tr key={row.key}>
                      <td className="py-3 text-sm text-slate-300 truncate max-w-[120px] block">{row.key}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{row.calls}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{formatUsd(row.cost_usd)}</td>
                    </tr>
                  ))}
                  {summary.by_model.length === 0 && (
                    <tr><td colSpan={3} className="py-4 text-center text-slate-500 text-sm">No data yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
          <div className="panel">
            <div className="panel-heading"><div><h3 className="font-semibold text-slate-100">Cost by Agent</h3></div></div>
            <div className="p-4">
              <table className="w-full text-sm divide-y divide-[#283650]">
                <thead>
                  <tr>
                    <th className="text-left text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Agent</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Calls</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_agent.map((row) => (
                    <tr key={row.key}>
                      <td className="py-3 text-sm text-slate-300">{row.key}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{row.calls}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{formatUsd(row.cost_usd)}</td>
                    </tr>
                  ))}
                  {summary.by_agent.length === 0 && (
                    <tr><td colSpan={3} className="py-4 text-center text-slate-500 text-sm">No data yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
          <div className="panel">
            <div className="panel-heading"><div><h3 className="font-semibold text-slate-100">Cost by Workflow</h3></div></div>
            <div className="p-4">
              <table className="w-full text-sm divide-y divide-[#283650]">
                <thead>
                  <tr>
                    <th className="text-left text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Workflow</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Calls</th>
                    <th className="text-right text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter pb-3">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_workflow.map((row) => (
                    <tr key={row.key}>
                      <td className="py-3 text-sm text-slate-300 truncate max-w-[120px] block">{row.label ?? row.key}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{row.calls}</td>
                      <td className="text-right py-3 text-sm text-slate-400">{formatUsd(row.cost_usd)}</td>
                    </tr>
                  ))}
                  {summary.by_workflow.length === 0 && (
                    <tr><td colSpan={3} className="py-4 text-center text-slate-500 text-sm">No data yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
