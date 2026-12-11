import { useState } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { Textarea } from "../../components/ui/Textarea";

export default function TaskCreateView() {
  const [projectId, setProjectId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<{ id: string; goal: string } | null>(null);

  const PRIORITY_OPTIONS = [
    { value: "low", label: "Low", color: "text-slate-400" },
    { value: "medium", label: "Medium", color: "text-blue-400" },
    { value: "high", label: "High", color: "text-amber-400" },
    { value: "critical", label: "Critical", color: "text-red-400" },
  ];

  async function submit(event: React.FormEvent): Promise<void> {
    event.preventDefault();
    if (!projectId || !title.trim() || !description.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createWorkflow({
        project_id: projectId,
        goal: title.trim(),
        context: context.trim() || undefined,
      });
      setSuccess({ id: created.workflow_id, goal: title.trim() });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task");
    } finally {
      setBusy(false);
    }
  }

  if (success) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[500px] px-4">
        <Card className="max-w-md w-full p-8 text-center">
          <div className="w-16 h-16 rounded-2xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center mx-auto mb-6">
            ✅
          </div>
          <h2 className="text-2xl font-bold text-slate-50 mb-2">Task Created</h2>
          <p className="text-slate-400 mb-6">
            Your AI workforce is now working on:<br />
            <span className="text-slate-100 font-medium block mt-2">"{success.goal}"</span>
          </p>
          <div className="flex gap-3 justify-center">
            <Button
              onClick={() => window.location.hash = `#/workflows/${success.id}`}
              variant="gradient-primary"
              size="lg"
            >
              View Workflow
            </Button>
            <Button
              onClick={() => window.location.hash = "#/projects"}
              variant="outline"
              size="lg"
            >
              Back to Projects
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Create Task</h1>
          <p className="text-slate-400">Submit a task to your AI workforce</p>
        </div>
        <a href="#/projects" className="text-sm text-indigo-400 hover:text-indigo-300">
          ← Back to Projects
        </a>
      </div>

      {error && (
        <div className="mb-6 p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      <Card className="p-6">
        <form onSubmit={submit} className="space-y-5">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Project
              </label>
              <select
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
              >
                <option value="">Select a project</option>
                <option value="new">+ Create New Project</option>
              </select>
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Priority
              </label>
              <select
                value={context ? context : ""}
                onChange={(e) => setContext(e.target.value)}
                className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-lg text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              >
                {PRIORITY_OPTIONS.map((p) => (
                  <option key={p.value} value={p.value} className={p.color}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <Input
            label="Task Title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Build a slugify function with tests"
            required
          />

          <Textarea
            label="Task Description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe what you want the AI workforce to build. Be specific about requirements and expected outcomes."
            required
          />

          <Textarea
            label="Additional Context (optional)"
            value={context}
            onChange={(e) => setContext(e.target.value)}
            placeholder="Any supporting information, files, or constraints the agents should know about..."
          />

          <div className="pt-4">
            <Button type="submit" loading={busy} disabled={busy || !projectId || !title.trim() || !description.trim()} size="lg" fullWidth variant="gradient-primary">
              Start AI Execution
            </Button>
          </div>
        </form>
      </Card>

      <div className="mt-6 p-4 rounded-xl bg-indigo-900/20 border border-indigo-500/30">
        <h4 className="font-semibold text-indigo-400 mb-2">What happens next?</h4>
        <ol className="text-sm text-slate-400 space-y-2 list-disc list-inside">
          <li>Your task is submitted to the Project Manager agent</li>
          <li>The PM creates an execution plan with task dependencies</li>
          <li>The plan awaits your approval in the Approvals inbox</li>
          <li>Once approved, specialist agents execute tasks in the Docker sandbox</li>
          <li>Code Reviewer and QA Engineer verify the implementation</li>
          <li>You receive the final deliverables</li>
        </ol>
      </div>
    </div>
  );
}