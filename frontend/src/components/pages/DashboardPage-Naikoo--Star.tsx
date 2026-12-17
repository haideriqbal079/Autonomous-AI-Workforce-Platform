import { useEffect, useState } from "react";
import {
  LayoutDashboard,
  ShieldAlert,
  PieChart,
  Sparkles,
  Users,
  ArrowUpRight,
  Building2,
} from "lucide-react";
import { api, type ProjectRead } from "../../api/client";

interface DashboardPageProps {
  setPage: (page: string) => void;
}

const STAGES = [
  { n: "01", label: "Create Project", status: "completed" as const },
  { n: "02", label: "Submit Request", status: "completed" as const },
  { n: "03", label: "Plan & Approve", status: "active" as const },
  { n: "04", label: "Execute Tasks", status: "pending" as const },
  { n: "05", label: "Review & QA", status: "pending" as const },
  { n: "06", label: "Deliver Artifacts", status: "pending" as const },
];

export default function DashboardPage({ setPage }: DashboardPageProps) {
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [activity, setActivity] = useState<import("../../api").AuditEventRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [projectsData, activityData] = await Promise.allSettled([
        api.listProjects(),
        api.listAuditEvents({ limit: 50 }),
      ]);
      if (projectsData.status === "fulfilled") {
        setProjects(projectsData.value.items || []);
      }
      if (activityData.status === "fulfilled") {
        const data = activityData.value;
        setActivity(Array.isArray(data) ? data : data.items || []);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const totalProjects = projects.length;
  const pendingApprovals = activity.filter((a) =>
    a.event_type?.includes("approval") || a.event_type?.includes("approve")
  ).length;

  const formatUsd = (value: number) =>
    new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: 4,
      maximumFractionDigits: 4,
    }).format(value);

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
      {/* Workflow Stages */}
      <section className="workflow-stages">
        {STAGES.map((stage, idx) => (
          <div key={stage.n} className={`workflow-stage ${stage.status}`}>
            <div className="workflow-stage-number">{stage.n}</div>
            <span className="workflow-stage-label">{stage.label}</span>
            {idx < STAGES.length - 1 && (
              <div className="workflow-stage-connector" />
            )}
          </div>
        ))}
      </section>

      {/* Hero Banner */}
      <section className="hero-banner">
        <div className="hero-text">
          <div className="hero-label">
            <Sparkles size={14} />
            AUTONOMOUS AI WORKFORCE
          </div>
          <h2>
            Build software with <span>autonomous agents.</span>
          </h2>
          <p>
            Create a project, submit your goal, and let your agent team
            plan, execute, review, and deliver — all inside a secure Docker sandbox.
          </p>
          <button onClick={() => setPage("Generate Task")}>
            Start a new project
            <ArrowUpRight size={16} />
          </button>
        </div>
        <div className="hero-visual">
          <div className="hero-orbit orbit-a" />
          <div className="hero-orbit orbit-b" />
          <div className="hero-target">
            <LayoutDashboard size={55} />
          </div>
          <div className="floating-card float-a">
            <Users size={17} />
            Agent team
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#34d399" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 11v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <path d="M2 11v7c0 3.5 3 7 7 7h7c-3.5 0-6-3.5-6-7z" />
              <line x1="7" x2="17" y1="5" y2="5" />
              <line x1="7" x2="17" y1="9" y2="9" />
              <line x1="7" x2="13" y1="13" y2="13" />
            </svg>
          </div>
          <div className="floating-card float-b">
            <Sparkles size={17} />
            Secure sandbox
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#34d399" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 11v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <path d="M2 11v7c0 3.5 3 7 7 7h7c-3.5 0-6-3.5-6-7z" />
              <line x1="7" x2="17" y1="5" y2="5" />
              <line x1="7" x2="17" y1="9" y2="9" />
              <line x1="7" x2="13" y1="13" y2="13" />
            </svg>
          </div>
        </div>
      </section>

      {/* Error Message */}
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
        <div className="stat-card" onClick={() => setPage("AI Workforce")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Active Agents</span>
            <div className="stat-icon purple"><Users size={19} /></div>
          </div>
          <strong className="stat-value">6</strong>
          <small className="stat-note">Specialist workforce</small>
          <span className="card-action">View agents<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
        <div className="stat-card" onClick={() => setPage("Approvals")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Pending Approvals</span>
            <div className="stat-icon orange"><ShieldAlert size={19} /></div>
          </div>
          <strong className="stat-value">{pendingApprovals}</strong>
          <small className="stat-note">Awaiting your decision</small>
          <span className="card-action">View approvals<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg></span>
        </div>
        <div className="stat-card" onClick={() => setPage("Costs")} style={{ cursor: "pointer" }}>
          <div className="stat-top">
            <span>Total Cost</span>
            <div className="stat-icon green"><PieChart size={19} /></div>
          </div>
          <strong className="stat-value">{formatUsd(0)}</strong>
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
              <p>Recent platform events</p>
            </div>
            <span className="period-label">Last 50 events</span>
          </div>
          <div className="chart-total">
            {activity.length}
            <small>events recorded</small>
          </div>
          <div className="chart" style={{ height: "260px" }}>
            {activity.length > 0 ? (
              <div className="flex flex-col items-center justify-center h-full">
                <div className="text-xs text-slate-500 mb-2">Activity timeline</div>
                <div className="w-full h-24 bg-[#1b2740] border border-[#283650] rounded-10 overflow-hidden relative">
                  {activity.slice(0, 20).map((_evt, i) => (
                    <div
                      key={i}
                      className="absolute left-0 top-0 bottom-0 w-1 bg-indigo-500/30"
                      style={{ left: `${(i / 19) * 100}%` }}
                    />
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex items-center justify-center h-full text-slate-500 text-sm">
                No activity yet. Create a task to get started.
              </div>
            )}
          </div>
        </div>

        <div className="panel distribution">
          <div className="panel-heading">
            <div>
              <h3>Agent Distribution</h3>
              <p>Tasks by assigned agent</p>
            </div>
          </div>
          <div className="distribution-content">
            <div className="distribution-number">
              {totalProjects}
              <small>Total Projects</small>
            </div>
            <div className="distribution-bars">
              <div className="priority-bar">
                <div>
                  <span>Project Manager</span>
                  <strong>1</strong>
                </div>
                <div className="bar-track"><i className="purple" style={{ width: "100%" }} /></div>
              </div>
              <div className="priority-bar">
                <div>
                  <span>Research Analyst</span>
                  <strong>1</strong>
                </div>
                <div className="bar-track"><i className="blue" style={{ width: "100%" }} /></div>
              </div>
              <div className="priority-bar">
                <div>
                  <span>Software Engineer</span>
                  <strong>1</strong>
                </div>
                <div className="bar-track"><i className="purple" style={{ width: "100%" }} /></div>
              </div>
              <div className="priority-bar">
                <div>
                  <span>Code Reviewer</span>
                  <strong>1</strong>
                </div>
                <div className="bar-track"><i className="amber" style={{ width: "100%" }} /></div>
              </div>
              <div className="priority-bar">
                <div>
                  <span>QA Engineer</span>
                  <strong>1</strong>
                </div>
                <div className="bar-track"><i className="green" style={{ width: "100%" }} /></div>
              </div>
            </div>
          </div>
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
            <ArrowUpRight size={15} />
          </button>
        </div>
        {projects.length > 0 ? (
          <div className="space-y-3">
            {projects.slice(0, 5).map((p) => (
              <div key={p.id} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]/50 cursor-pointer hover:bg-[#1e293b]" onClick={() => setPage(`Workflow:${p.id}`)}>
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
          <div className="empty-state">
            <Building2 size={30} />
            <strong>No projects yet</strong>
            <p>Create your first project to start building with AI agents.</p>
            <button className="primary-btn mt-4" onClick={() => setPage("Generate Task")}>
              <Sparkles size={16} />
              Create project
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
