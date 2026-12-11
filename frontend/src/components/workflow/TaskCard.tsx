import { Link } from "react-router-dom";
import { cn } from "../../lib/utils";
import { agentColor, agentDisplayName, formatRelativeTime } from "../../lib/utils";

interface TaskCardProps {
  task: {
    id: string;
    title: string;
    description: string | null;
    acceptance_criteria: string[];
    assigned_agent: string;
    status: string;
    attempt: number;
    depends_on: string[];
    error: string | null;
  };
  onArtifactClick?: (id: string) => void;
}

export function TaskCard({ task }: TaskCardProps) {
  const displayName = agentDisplayName(task.assigned_agent);

  return (
    <Link to={`/workflows/${task.id}`} className="block">
      <div className="bg-gray-900 border border-gray-700 rounded-xl p-4 hover:border-gray-600 hover:shadow-lg transition-all duration-200 cursor-pointer">
        <div className="flex items-start justify-between mb-3">
          <div className="flex items-center gap-2">
            <div className={cn("w-8 h-8 rounded-lg flex items-center justify-center text-white font-bold", agentColor(task.assigned_agent).replace("border-", "bg-").replace("/20", ""))}>
              {task.assigned_agent.charAt(0).toUpperCase()}
            </div>
            <span className="font-semibold text-sm text-gray-200">{displayName}</span>
          </div>
          <span className={cn("px-2 py-0.5 rounded text-[10px] font-bold uppercase", 
            task.status === "done" ? "bg-green-900/30 text-green-400 border border-green-500/30" :
            task.status === "failed" ? "bg-red-900/30 text-red-400 border border-red-500/30" :
            task.status === "running" ? "bg-blue-900/30 text-blue-400 border border-blue-500/30" :
            "bg-gray-800 text-gray-400 border border-gray-700"
          )}>
            {task.status}
          </span>
        </div>
        <h4 className="font-medium text-base text-gray-100 mb-2">{task.title}</h4>
        {task.description && (
          <p className="text-xs text-gray-500 mb-3 line-clamp-2">{task.description}</p>
        )}
        <div className="flex items-center gap-2 text-xs text-gray-600 mb-3">
          <span>Attempt {task.attempt}</span>
          {task.depends_on.length > 0 && <span>• {task.depends_on.length} dep{task.depends_on.length > 1 ? "s" : ""}</span>}
          <span>• {formatRelativeTime(null)}</span>
        </div>
        {task.acceptance_criteria.length > 0 && (
          <div className="mb-3">
            <p className="text-[10px] font-bold text-gray-500 uppercase tracking-tighter mb-1">Acceptance Criteria</p>
            <ul className="list-disc list-inside text-xs text-gray-400 space-y-0.5">
              {task.acceptance_criteria.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}
        {task.error && (
          <div className="bg-red-900/20 border border-red-500/30 rounded-lg p-2">
            <p className="text-xs text-red-300">{task.error}</p>
          </div>
        )}
      </div>
    </Link>
  );
}