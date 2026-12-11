import { useCallback, useEffect, useState } from "react";
import { api, type ProjectList, type ProjectRead } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { formatRelativeTime } from "../../lib/utils";

export default function ProjectsView() {
  const [projects, setProjects] = useState<ProjectList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newProjectName, setNewProjectName] = useState("");
  const [newProjectDesc, setNewProjectDesc] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setError(null);
      const list = await api.listProjects();
      setProjects(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function createProject(event: React.FormEvent): Promise<void> {
    event.preventDefault();
    if (!newProjectName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createProject({
        name: newProjectName.trim(),
        description: newProjectDesc.trim() || undefined,
      });
      setNewProjectName("");
      setNewProjectDesc("");
      await refresh();
      window.location.hash = `#/projects/${created.id}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setBusy(false);
    }
  }

  if (!projects) {
    return (
      <div className="flex flex-col items-center justify-center h-[500px]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading projects…</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Projects</h1>
          <p className="text-slate-400">Organize your AI workflows by project</p>
        </div>
        <Button
          onClick={() => { window.location.hash = "#/projects/new"; }}
          variant="gradient-primary"
          size="lg"
        >
          + New Project
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      <Card className="p-6">
        <h3 className="font-semibold text-slate-100 mb-4">Create Project</h3>
        <form onSubmit={createProject} className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="flex flex-col">
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
              Project Name
            </label>
            <input
              type="text"
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="e.g. Customer Portal"
              className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              required
            />
          </div>
          <div className="flex flex-col">
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
              Description (optional)
            </label>
            <input
              type="text"
              value={newProjectDesc}
              onChange={(e) => setNewProjectDesc(e.target.value)}
              placeholder="What is this project about?"
              className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
            />
          </div>
          <Button type="submit" loading={busy} disabled={busy || !newProjectName.trim()} variant="gradient-primary">
            Create Project
          </Button>
        </form>
      </Card>

      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-slate-100">Your Projects</h3>
        {projects && projects.total > 0 && (
          <span className="text-xs text-slate-500">{projects.total} project{projects.total > 1 ? "s" : ""}</span>
        )}
      </div>

      {projects.items.length === 0 ? (
        <div className="empty-state">
          <div className="w-16 h-16 rounded-2xl bg-slate-800 border border-slate-700 flex items-center justify-center text-3xl mx-auto mb-4">
            📁
          </div>
          <h4 className="font-semibold text-slate-200">No projects yet</h4>
          <p className="text-slate-500 text-sm">Create your first project to start building with AI agents.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {projects.items.map((project) => (
            <ProjectCard key={project.id} project={project} onClick={() => window.location.hash = `#/projects/${project.id}`} />
          ))}
        </div>
      )}
    </div>
  );
}

interface ProjectCardProps {
  project: ProjectRead;
  onClick: () => void;
}

function ProjectCard({ project, onClick }: ProjectCardProps) {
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
        <span className="text-indigo-400">View →</span>
      </div>
    </div>
  );
}