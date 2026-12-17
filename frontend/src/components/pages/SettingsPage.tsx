import { useCallback, useEffect, useState } from "react";
import { Activity, Database, RefreshCw, Server } from "lucide-react";
import { api, type HealthResponse, type ReadinessResponse } from "../../api/client";

interface SettingsPageProps {
  onBack: () => void;
}

export default function SettingsPage({ onBack }: SettingsPageProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [live, ready] = await Promise.all([api.health(), api.readiness()]);
      setHealth(live);
      setReadiness(ready);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load platform status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const checks = readiness?.checks ?? {};

  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <div className="eyebrow">PLATFORM</div>
          <h1>Settings</h1>
          <p>Review service health and runtime configuration without exposing secrets.</p>
        </div>
        <button className="secondary-btn" onClick={() => void refresh()} disabled={loading}>
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
          Refresh status
        </button>
      </header>

      {error && <div className="error-message" role="alert">{error}</div>}

      <section className="panel">
        <div className="panel-heading"><div><h2>Runtime</h2><p>Values reported by the running backend.</p></div></div>
        <div className="grid gap-4 p-4 sm:grid-cols-3">
          <div className="stat-card"><Activity size={18} /><span>API</span><strong>{health?.status ?? "Loading"}</strong></div>
          <div className="stat-card"><Server size={18} /><span>Environment</span><strong>{health?.environment ?? "—"}</strong></div>
          <div className="stat-card"><Database size={18} /><span>Version</span><strong>{health?.version ?? "—"}</strong></div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-heading"><div><h2>Dependencies</h2><p>Readiness checks for persistent storage and the job queue.</p></div></div>
        <div className="divide-y divide-slate-800 px-4">
          {Object.entries(checks).map(([name, check]) => (
            <div key={name} className="flex items-center justify-between gap-4 py-4">
              <div><strong className="capitalize">{name}</strong><p className="text-xs text-slate-500">{name === "redis" ? "arq queue and ephemeral coordination" : name === "worker" ? "Active arq worker heartbeat" : "PostgreSQL application data and workflow checkpoints"}</p></div>
              <span className={`rounded-full border px-2.5 py-1 text-xs ${check.ok ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" : "border-rose-500/30 bg-rose-500/10 text-rose-300"}`}>
                {check.ok ? "Connected" : `Unavailable${check.detail ? ` · ${check.detail}` : ""}`}
              </span>
            </div>
          ))}
          {!readiness && !error && <p className="py-4 text-sm text-slate-500">Checking dependencies…</p>}
          {readiness && Object.keys(checks).length === 0 && <p className="py-4 text-sm text-slate-500">The backend returned no dependency checks.</p>}
        </div>
      </section>

      <section className="panel p-5">
        <h2>Configuration and credentials</h2>
        <p className="mt-2 text-sm text-slate-400">Runtime configuration is managed by the local environment. API keys and secret values are never displayed here. Configure LLM credentials only when you are ready to enable live agent calls.</p>
        <button className="primary-btn mt-5" onClick={onBack}>Back to dashboard</button>
      </section>
    </div>
  );
}
