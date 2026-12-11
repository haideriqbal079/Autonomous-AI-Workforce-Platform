import { agentColor, agentDisplayName, iconForAgent, statusLabel } from "../../lib/utils";

interface TaskNode {
  id: string;
  title: string;
  description: string | null;
  acceptance_criteria: string[];
  assigned_agent: string;
  status: string;
  attempt: number;
  depends_on: string[];
  error: string | null;
}

interface WorkflowTimelineProps {
  tasks: TaskNode[];
  onRetry?: (taskId: string) => void;
}

const statusOrder: Record<string, number> = {
  pending: 0,
  ready: 0,
  running: 1,
  review: 1,
  done: 2,
  failed: 3,
  cancelled: 4,
};

export function WorkflowTimeline({ tasks, onRetry }: WorkflowTimelineProps) {
  const sortedTasks = [...tasks].sort((a, b) => {
    const aOrder = statusOrder[a.status] ?? 0;
    const bOrder = statusOrder[b.status] ?? 0;
    if (aOrder !== bOrder) return bOrder - aOrder;
    return a.title.localeCompare(b.title);
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-semibold text-slate-100">Task Execution Timeline</h3>
        <span className="text-xs font-medium text-slate-500">
          {tasks.filter(t => t.status === "done").length}/{tasks.length} completed
        </span>
      </div>

      <div className="relative">
        <div className="absolute left-3 top-0 bottom-0 w-[2px] bg-slate-800 -z-10" />

        {sortedTasks.map((task, index) => {
          const isLast = index === sortedTasks.length - 1;
          return (
            <div key={task.id} className="relative mb-8 pl-8">
              {/* Connector line */}
              {!isLast && (
                <div className="absolute top-12 bottom-[calc(100%-48px)] left-[2px] w-[2px] bg-slate-800 -z-10" />
              )}

              {/* Status dot */}
              <div
                className="absolute left-[calc(50%-5px)] top-[calc(50%-5px)] w-4 h-4 rounded-full border-2 border-slate-900"
                style={{
                  borderColor:
                    task.status === "done"
                      ? "var(--color-emerald-500)"
                      : task.status === "running"
                      ? "var(--color-blue-500)"
                      : task.status === "failed"
                      ? "var(--color-red-500)"
                      : task.status === "waiting_approval"
                      ? "var(--color-amber-500)"
                      : "var(--color-slate-500)",
                }}
              ></div>

              <div className={cn(
                "bg-slate-900/50 border border-slate-700/50 rounded-2xl p-4 backdrop-blur-sm",
                task.status === "running" && "ring-2 ring-blue-500/30 shadow-blue-500/10",
                task.status === "failed" && "ring-2 ring-red-500/30 shadow-red-500/10",
                task.status === "done" && "ring-2 ring-emerald-500/30 shadow-emerald-500/10",
              )}
              >
                <div className="flex items-start gap-3 mb-2">
                  <div className={`w-8 h-8 rounded-lg flex items-center justify-center font-bold text-white text-sm ${agentColor(task.assigned_agent).replace("text-", "bg-").replace("400", "20")}`}>
                    {iconForAgent(task.assigned_agent)}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-0.5">
                      <span className="text-xs font-bold" style={{ color: agentColor(task.assigned_agent) }}>
                        {agentDisplayName(task.assigned_agent)}
                      </span>
                      <span className={`text-[10px] font-bold border rounded-full px-1.5 py-0.5 ${
                        task.status === "done"
                          ? "text-emerald-400 border-emerald-500/30"
                          : task.status === "running"
                          ? "text-blue-400 border-blue-500/30"
                          : task.status === "failed"
                          ? "text-red-400 border-red-500/30"
                          : task.status === "waiting_approval"
                          ? "text-amber-400 border-amber-500/30"
                          : "text-slate-500 border-slate-600/30"
                      }`}>
                        {statusLabel(task.status)}
                      </span>
                      {task.attempt > 1 && (
                        <span className="text-[10px] text-slate-500">Attempt {task.attempt}</span>
                      )}
                    </div>
                    <h4 className="font-medium text-base text-slate-200 mb-1">{task.title}</h4>
                    {task.description && (
                      <p className="text-xs text-slate-500 mb-2 line-clamp-2">{task.description}</p>
                    )}
                    <div className="flex items-center gap-3 text-xs text-slate-500 mb-2">
                      <span>{task.depends_on.length} dependencies</span>
                      {task.acceptance_criteria.length > 0 && (
                        <span className="flex items-center gap-1">
                          <span className="text-purple-400">✓</span>
                          {task.acceptance_criteria.length} criteria
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {task.error && (
                  <div className="bg-red-900/30 border border-red-500/30 rounded-lg p-3 mt-3">
                    <div className="flex items-start gap-2">
                      <span className="text-red-500">⚠</span>
                      <p className="text-xs text-red-300 leading-relaxed">{task.error}</p>
                    </div>
                  </div>
                )}

                {onRetry && task.status === "failed" && (
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onRetry(task.id);
                    }}
                    className="mt-3 flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-red-400 hover:bg-red-500/10 hover:border-red-500/50 hover:text-red-300 transition-colors"
                  >
                    ↻ Retry Task
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}