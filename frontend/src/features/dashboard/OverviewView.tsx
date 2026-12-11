import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type ProjectList } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { formatRelativeTime } from "../../lib/utils";

export default function OverviewView() {
  const [projects, setProjects] = useState<ProjectList | null>(null);
  const [approvals, setApprovals] = useState<{ total: number; pending: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  const AGENT_STATUSES = [
    { agent: "project_manager", label: "Project Manager", icon: "📋", color: "text-indigo-400" },
    { agent: "research_analyst", label: "Research Analyst", icon: "🔍", color: "text-blue-400" },
    { agent: "software_engineer", label: "Software Engineer", icon: "💻", color: "text-purple-400" },
    { agent: "data_analyst", label: "Data Analyst", icon: "📊", color: "text-teal-400" },
    { agent: "code_reviewer", label: "Code Reviewer", icon: "🛡️", color: "text-amber-400" },
    { agent: "qa_engineer", label: "QA Engineer", icon: "✅", color: "text-emerald-400" },
  ];

  const loadDashboard = async () => {
    try {
      setLoading(true);
      const [projectsRes, approvalsRes] = await Promise.allSettled([
        api.listProjects(),
        api.listApprovals(),
      ]);

      if (projectsRes.status === "fulfilled") {
        setProjects(projectsRes.value);
      }
      if (approvalsRes.status === "fulfilled") {
        const items = approvalsRes.value.items;
        setApprovals({
          total: items.length,
          pending: items.filter((a) => a.status === "pending").length,
        });
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDashboard();
  }, []);

  const projectItems = projects?.items ?? [];
  const totalProjects = projects?.total ?? 0;
  const pendingApprovals = approvals?.pending ?? 0;

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-[500px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading dashboard…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Welcome header */}
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Dashboard</h1>
          <p className="text-slate-400">Your AI workforce command center</p>
        </div>
        <Button
          onClick={() => navigate("/tasks")}
          variant="gradient-primary"
          size="lg"
        >
          + Create Task
        </Button>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-4">
        <StatCard
          title="Projects"
          value={totalProjects}
          subtitle="Active projects"
          color="bg-indigo-500/10 text-indigo-400 border border-indigo-500/20"
        />
        <StatCard
          title="Agents"
          value={6}
          subtitle="Specialist workforce"
          color="bg-blue-500/10 text-blue-400 border border-blue-500/20"
        />
        <StatCard
          title="Pending Approval"
          value={pendingApprovals}
          subtitle="Awaiting your decision"
          color="bg-amber-500/10 text-amber-400 border border-amber-500/20"
        />
        <StatCard
          title="Workflows"
          value="—"
          subtitle="Use Projects to start"
          color="bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
        />
        <StatCard
          title="Total Cost"
          value="$0.0000"
          subtitle="View Costs dashboard"
          color="bg-purple-500/10 text-purple-400 border border-purple-500/20"
        />
        <StatCard
          title="Tokens"
          value="0"
          subtitle="LLM usage tracking"
          color="bg-teal-500/10 text-teal-400 border border-teal-500/20"
        />
      </div>

      {/* Recent Projects */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-semibold text-slate-100">Recent Projects</h3>
            <Link to="/projects" className="text-sm text-indigo-400 hover:text-indigo-300">
              View all →
            </Link>
          </div>
          {projectItems.length === 0 ? (
            <div className="empty-state">
              <div className="w-16 h-16 rounded-2xl bg-slate-800 border border-slate-700 flex items-center justify-center text-3xl mx-auto mb-4">
                📁
              </div>
              <h4 className="font-semibold text-slate-200">No projects yet</h4>
              <p className="text-slate-500 text-sm">Create your first project to start building with AI agents.</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {projectItems.map((project) => (
                <ProjectCard key={project.id} project={project} onClick={() => navigate(`/projects/${project.id}`)} />
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-1">
          <div className="space-y-6">
            <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6">
              <h3 className="font-semibold text-slate-100 mb-4">AI Workforce Status</h3>
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                {AGENT_STATUSES.map((a) => (
                  <div key={a.agent} className="p-3 rounded-xl bg-slate-800/50 border border-slate-700/50">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-slate-300">{a.label}</span>
                      <span className={`text-[10px] px-1.5 py-0.5 rounded-full ${a.color}`}>
                        Available
                      </span>
                    </div>
                    <div className="w-full h-1.5 bg-slate-700 rounded-full overflow-hidden">
                      <div className="h-full bg-slate-600" style={{ width: "0%" }}></div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6">
              <h3 className="font-semibold text-slate-100 mb-4">Quick Actions</h3>
              <div className="space-y-3">
                <button
                  onClick={() => navigate("/projects")}
                  className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                >
                  <span>📁</span>
                  <span>Create Project</span>
                </button>
                <button
                  onClick={() => navigate("/tasks")}
                  className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                >
                  <span>✅</span>
                  <span>Create Task</span>
                </button>
                <button
                  onClick={() => navigate("/approvals")}
                  className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                >
                  <span>⏳</span>
                  <span>Review Approvals</span>
                </button>
                <button
                  onClick={() => navigate("/workforce")}
                  className="w-full flex items-center gap-3 px-4 py-3 rounded-xl bg-slate-800 border border-slate-700 text-slate-300 hover:bg-slate-700 hover:border-slate-600 transition-all text-left"
                >
                  <span>🤖</span>
                  <span>AI Workforce</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Getting Started */}
      <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-slate-100">Getting Started</h3>
          <Link to="/tasks" className="text-sm text-indigo-400 hover:text-indigo-300">
            Start building →
          </Link>
        </div>
        <div className="space-y-3">
          {[
            { step: "1", title: "Create a Project", desc: "Organize your work into projects with clear ownership" },
            { step: "2", title: "Submit a Task", desc: "Describe your goal in plain language" },
            { step: "3", title: "Review & Approve", desc: "Approve the PM's plan before execution begins" },
            { step: "4", title: "Review Results", desc: "Code review, QA testing, and final delivery" },
          ].map((item) => (
            <div key={item.step} className="flex items-center gap-3 p-3 rounded-lg bg-slate-800/50 border border-slate-700/50">
              <span className="w-6 h-6 rounded-full bg-indigo-600 text-white text-xs font-bold flex items-center justify-center">{item.step}</span>
              <div>
                <div className="font-medium text-sm text-slate-200">{item.title}</div>
                <div className="text-[10px] text-slate-500">{item.desc}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function StatCard({ title, value, subtitle, color }: { title: string; value: number | string; subtitle: string; color: string }) {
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

function ProjectCard({ project, onClick }: { project: { id: string; name: string; description: string | null; created_at: string }; onClick: () => void }) {
  return (
    <div
      className="bg-slate-900 border border-slate-700 rounded-2xl p-5 hover:border-indigo-500/50 hover:shadow-lg shadow-slate-900/20 transition-all duration-200 cursor-pointer group"
      onClick={onClick}
    >
      <div className="flex items-start justify-between mb-3">
        <div className="w-10 h-10 rounded-xl bg-indigo-500/20 text-indigo-400 flex items-center justify-center font-bold group-hover:bg-indigo-500 group-hover:text-white transition-colors">
          {project.name.charAt(0).toUpperCase()}
        </div>
        <span className="text-[10px] font-bold text-slate-500 uppercase tracking-tighter">Active</span>
      </div>
      <h4 className="font-semibold text-slate-200 mb-1">{project.name}</h4>
      {project.description && (
        <p className="text-xs text-slate-500 mb-4 line-clamp-2">{project.description}</p>
      )}
      <div className="flex items-center justify-between text-[10px] text-slate-500 mt-3 pt-3 border-t border-slate-800">
        <span>{formatRelativeTime(project.created_at)}</span>
        <span>View →</span>
      </div>
    </div>
  );
}

function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}