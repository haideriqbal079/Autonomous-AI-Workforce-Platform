import { cn } from "../../lib/utils";
import { agentDisplayName, iconForAgent } from "../../lib/utils";

interface AgentNodeProps {
  agent: string;
  status: string;
  title: string;
  description?: string;
  attempt?: number;
  error?: string;
  durationMs?: number;
  artifacts?: Array<{ id: string; name: string; kind: string }>;
  onArtifactClick?: (id: string) => void;
}

const agentColors: Record<string, string> = {
  project_manager: "border-indigo-500/20 bg-indigo-500/5 text-indigo-400",
  research_analyst: "border-blue-500/20 bg-blue-500/5 text-blue-400",
  software_engineer: "border-violet-500/20 bg-violet-500/5 text-violet-400",
  data_analyst: "border-cyan-500/20 bg-cyan-500/5 text-cyan-400",
  code_reviewer: "border-amber-500/20 bg-amber-500/5 text-amber-400",
  qa_engineer: "border-green-500/20 bg-green-500/5 text-green-400",
  orchestrator: "border-gray-500/20 bg-gray-500/5 text-gray-400",
};

export function AgentNode({
  agent,
  status,
  title,
  description,
  attempt,
  error,
  durationMs,
  artifacts,
  onArtifactClick,
}: AgentNodeProps) {
  const color = agentColors[agent] ?? agentColors.orchestrator;
  const statusColorMap: Record<string, string> = {
    pending: "text-gray-400 border-gray-700",
    ready: "text-gray-400 border-gray-700",
    running: "text-blue-400 border-blue-500/50",
    review: "text-amber-400 border-amber-500/50",
    done: "text-green-400 border-green-500/50",
    failed: "text-red-400 border-red-500/50",
    waiting_approval: "text-amber-400 border-amber-500/50",
  };

  const statusStyles = statusColorMap[status] ?? statusColorMap.pending;
  const displayName = agentDisplayName(agent);
  const icon = iconForAgent(agent);
  const statusBg = status === "running" ? "var(--color-blue-500)" : status === "done" ? "var(--color-green-500)" : status === "failed" ? "var(--color-red-500)" : "var(--color-gray-500)";

  return (
    <div className="group relative">
      <div className={cn(
        "relative p-5 rounded-xl border border-gray-700/50 bg-gray-900/50 transition-all duration-300 hover:border-gray-600",
        color,
        status === "running" && "ring-2 ring-blue-500/30 shadow-blue-500/10",
        status === "failed" && "ring-2 ring-red-500/30 shadow-red-500/10",
        status === "done" && "ring-2 ring-green-500/30 shadow-green-500/10",
      )}>
        {/* Status badge top-right */}
        <div className="absolute top-3 right-3 flex items-center gap-1.5">
          <div
            className="w-2 h-2 rounded-full"
            style={{ backgroundColor: statusBg }}
          />
          <span className={cn("text-[10px] font-bold uppercase tracking-tighter", statusStyles.split(" ")[0])}>
            {statusLabel(status)}
          </span>
        </div>

        <div className="flex items-start gap-3">
          <div className={cn("shrink-0 w-10 h-10 rounded-lg flex items-center justify-center font-bold text-white", color.split(" ")[0])}>
            {icon}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-1">
              <h4 className="font-semibold text-sm text-gray-100">{displayName}</h4>
              <span className="text-[10px] font-bold text-gray-500 uppercase tracking-tighter">
                {statusLabel(status)}
              </span>
              {attempt !== undefined && (
                <span className="text-[10px] text-gray-600">Attempt {attempt}</span>
              )}
            </div>
            <h5 className="font-medium text-base text-gray-200 mb-1">{title}</h5>
            {description && <p className="text-xs text-gray-500 mb-3 line-clamp-2">{description}</p>}

            {/* Meta row */}
            <div className="flex items-center gap-3 text-xs text-gray-600 mb-3">
              {durationMs !== null && durationMs !== undefined && (
                <span>⏱ {durationMs}ms</span>
              )}
              {artifacts && artifacts.length > 0 && (
                <span className="flex items-center gap-1 cursor-pointer hover:text-indigo-400" onClick={() => onArtifactClick?.(artifacts[0].id)}>
                  📦 {artifacts.length} artifact{artifacts.length > 1 ? "s" : ""}
                </span>
              )}
            </div>

            {error && (
              <div className="bg-red-900/20 border border-red-500/30 rounded-lg p-3">
                <div className="flex items-start gap-2">
                  <span className="text-red-500">⚠</span>
                  <p className="text-xs text-red-300 leading-relaxed">{error}</p>
                </div>
              </div>
            )}

            {/* Artifacts preview */}
            {artifacts && artifacts.length > 0 && !error && (
              <div className="flex flex-wrap gap-2 mt-3">
                {artifacts.slice(0, 3).map((a) => (
                  <button
                    key={a.id}
                    onClick={() => onArtifactClick?.(a.id)}
                    className="flex items-center gap-1.5 px-2 py-1.5 rounded-md bg-gray-800 border border-gray-700 text-xs text-gray-400 hover:border-indigo-500 hover:text-indigo-400 transition-colors"
                  >
                    <span>{a.kind === "code_file" ? "📄" : a.kind === "report" ? "📊" : a.kind === "review" ? "🛡️" : a.kind === "qa_report" ? "✅" : "📦"}</span>
                    <span className="truncate max-w-[120px]">{a.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    pending: "Pending",
    ready: "Ready",
    running: "Running",
    review: "Review",
    done: "Done",
    failed: "Failed",
    cancelled: "Cancelled",
    approved: "Approved",
    rejected: "Rejected",
    waiting_approval: "Waiting Approval",
    planning: "Planning",
    completed: "Completed",
  };
  return map[status] ?? status;
}