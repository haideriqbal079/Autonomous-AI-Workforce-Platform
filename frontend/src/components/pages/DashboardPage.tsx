import { useEffect, useState } from "react";
import { Building2, Monitor, ShieldAlert, PieChart, Sparkles } from "lucide-react";
import { api, type ApprovalListResponse, type AuditEventList, type AuditEventRead, type CostSummary, type ProjectList, type ProjectRead } from "../../api";

interface DashboardPageProps {
  setPage: (page: string) => void;
}

export default function DashboardPage({ setPage }: DashboardPageProps) {
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [activity, setActivity] = useState<AuditEventRead[]>([]);
  const [pendingApprovalCount, setPendingApprovalCount] = useState<number | null>(null);
  const [totalCost, setTotalCost] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [projectsData, activityData] = await Promise.all([
        api<ProjectList>("/api/projects"),
        api<AuditEventList>("/api/audit?limit=50")
      ]);
      setProjects(projectsData.items || []);
      setActivity(activityData.items);
      const [approvalsResult, costsResult] = await Promise.allSettled([
        api<ApprovalListResponse>("/api/approvals?status=pending"),
        api<CostSummary>("/api/costs")
      ]);
      setPendingApprovalCount(approvalsResult.status === "fulfilled" ? approvalsResult.value.total : null);
      setTotalCost(costsResult.status === "fulfilled" ? costsResult.value.cost_usd : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const totalProjects = projects.length;
  const formatUsd = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 4, maximumFractionDigits: 4 }).format(value);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[400px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading dashboard…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <section className="hero-banner">
        <div className="hero-text">
          <div className="hero-label">
            <Sparkles size={14} />
            YOUR AI RESEARCH ASSISTANT
          </div>
          <h2>
            Find your next <span>big opportunity.</span>
          </h2>
          <p>
            Let your AI agent discover, research and qualify
            potential clients while you focus on growing your business.
          </p>
          <button onClick={() => setPage("Generate Task")}>
            Start discovering
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5 12h14" />
              <path d="m12 5 7 7-7 7" />
            </svg>
          </button>
        </div>
        <div className="hero-visual">
          <div className="hero-orbit orbit-a" />
          <div className="hero-orbit orbit-b" />
          <div className="hero-target">
            <svg width="55" height="55" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" />
              <circle cx="12" cy="12" r="3" />
            </svg>
          </div>
          <div className="floating-card float-a">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 10c0 4-3 5-4 6v-6h4c-1 1-4 6-4 6z" />
              <path d="M2 11v7c0 3.5 3 7 7 7h7c-3.5 0-6-3.5-6-7z" />
            </svg>
            Company discovery
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#34d399" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 11v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <path d="M22 4v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <line x1="7" x2="17" y1="5" y2="5" />
              <line x1="7" x2="17" y1="9" y2="9" />
              <line x1="7" x2="13" y1="13" y2="13" />
            </svg>
          </div>
          <div className="floating-card float-b">
            <Sparkles size={17} />
            AI qualification
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#34d399" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 11v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <path d="M22 4v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <line x1="7" x2="17" y1="5" y2="5" />
              <line x1="7" x2="17" y1="9" y2="9" />
              <line x1="7" x2="13" y1="13" y2="13" />
            </svg>
          </div>
        </div>
      </section>

      {/* Error Message */}
      {error && (
        <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Stat Cards */}
      <section className="stats-grid">
        <div className="stat-card" onClick={() => setPage("All Projects")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Total Projects</span>
            <div className="stat-icon blue"><Building2 size={19} /></div>
          </div>
          <strong className="stat-value">{totalProjects}</strong>
          <small className="stat-note">Saved in your workspace</small>
          <span className="card-action">View projects<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
        <div className="stat-card" onClick={() => setPage("Audit Log")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Recent events</span>
            <div className="stat-icon purple"><Monitor size={19} /></div>
          </div>
          <strong className="stat-value">{activity.length}</strong>
          <small className="stat-note">Events returned by the audit log</small>
          <span className="card-action">View audit log<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
        <div className="stat-card" onClick={() => setPage("Approvals")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Pending Approvals</span>
            <div className="stat-icon orange"><ShieldAlert size={19} /></div>
          </div>
          <strong className="stat-value">{pendingApprovalCount ?? "—"}</strong>
          <small className="stat-note">Awaiting your decision</small>
          <span className="card-action">View approvals<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
        <div className="stat-card" onClick={() => setPage("Costs")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Total Cost</span>
            <div className="stat-icon green"><PieChart size={19} /></div>
          </div>
          <strong className="stat-value">{totalCost === null ? "—" : formatUsd(totalCost)}</strong>
          <small className="stat-note">LLM usage tracking</small>
          <span className="card-action">View costs<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
      </section>

      {/* Dashboard Grid */}
      <section className="dashboard-grid">
        <div className="panel">
          <div className="panel-heading">
            <div>
              <h3>Workflow Activity</h3>
              <p>Recent audit events</p>
            </div>
            <span className="period-label">Last 50 events</span>
          </div>
          <div className="chart-total">
            {activity.length}
            <small>events recorded</small>
          </div>
          <div className="chart" style={{ height: "260px" }}>
            {activity.length > 0 ? (
              <div className="flex items-center justify-center h-full text-slate-500 text-sm">
                Activity chart (recharts integration pending)
              </div>
            ) : (
              <div className="flex items-center justify-center h-full text-slate-500 text-sm">
                No activity yet. Create a task to get started.
              </div>
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-heading">
            <div>
              <h3>Recent audit activity</h3>
              <p>Latest events returned by the backend</p>
            </div>
          </div>
          <ul className="space-y-2 p-4">
            {activity.slice(0, 5).map((event) => (
              <li key={event.id} className="flex items-start justify-between gap-3 rounded-lg bg-slate-800/50 p-3">
                <span className="min-w-0"><strong className="block truncate text-sm text-slate-200">{event.event_type.replaceAll("_", " ")}</strong><small className="text-slate-500">{event.actor}</small></span>
                <time className="shrink-0 text-xs text-slate-500">{new Date(event.created_at).toLocaleString()}</time>
              </li>
            ))}
            {activity.length === 0 && <li className="py-8 text-center text-sm text-slate-500">No audit events are available.</li>}
          </ul>
        </div>
      </section>

      {/* Recent Projects */}
      <section className="panel recent-panel">
        <div className="panel-heading">
          <div>
            <h3>Recent Projects</h3>
            <p>Your latest workspace projects</p>
          </div>
          <button
            className="view-all"
            onClick={() => setPage("All Projects")}
          >
            View all projects
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5 12h14" />
              <path d="m12 5 7 7-7 7" />
            </svg>
          </button>
        </div>
        {projects.length > 0 ? (
          <div className="space-y-3">
            {projects.slice(0, 5).map((p) => (
              <div key={p.id} className="flex items-center gap-3 p-3 rounded-xl bg-slate-800/50 border border-slate-700/50 cursor-pointer hover:bg-slate-800" onClick={() => setPage(`My Tasks:${p.id}`)}>
                <div className="w-8 h-8 rounded-lg bg-indigo-500/20 text-indigo-400 flex items-center justify-center font-bold">
                  {p.name.charAt(0).toUpperCase()}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-sm text-slate-200">{p.name}</div>
                  {p.description && <div className="text-xs text-slate-500 line-clamp-1">{p.description}</div>}
                </div>
                <span className="text-xs text-slate-500">{new Date(p.created_at).toLocaleDateString()}</span>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState onClick={() => setPage("Generate Task")} />
        )}
      </section>
    </div>
  );
}

function EmptyState({ onClick }: { onClick?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center p-8 text-center">
      <div className="w-12 h-12 rounded-xl bg-[#141d31] border border-[#283650] flex items-center justify-center text-2xl mb-4">
        <Building2 size={24} />
      </div>
      <strong className="text-white">No items found yet</strong>
      <p className="text-slate-500 text-sm mt-2">Create your first item to get started.</p>
      {onClick && (
        <button className="primary-btn mt-4" onClick={onClick}>
          <Sparkles size={16} />
          Create item
        </button>
      )}
    </div>
  );
}
