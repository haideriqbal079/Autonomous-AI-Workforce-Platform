import { agentColor } from "../../lib/utils";

interface PipelineAgent {
  key: string;
  label: string;
  description: string;
  icon: string;
  color: string;
  status: "idle" | "active" | "completed" | "failed" | "blocked";
  progress: number;
  currentTask?: string;
}

const AGENTS: PipelineAgent[] = [
  {
    key: "project_manager",
    label: "Project Manager",
    description: "Creates task plan & DAG",
    icon: "📋",
    color: "text-indigo-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "dag_scheduler",
    label: "DAG Scheduler",
    description: "Orders task dependencies",
    icon: "🔗",
    color: "text-blue-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "approval_gate",
    label: "Approval Gate",
    description: "Human review checkpoint",
    icon: "⏳",
    color: "text-amber-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "software_engineer",
    label: "Software Engineer",
    description: "Writes code in sandbox",
    icon: "💻",
    color: "text-purple-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "code_reviewer",
    label: "Code Reviewer",
    description: "Reviews code quality",
    icon: "🛡️",
    color: "text-orange-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "qa_engineer",
    label: "QA Engineer",
    description: "Runs tests & verifies",
    icon: "✅",
    color: "text-emerald-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "revision_loop",
    label: "Revision Loop",
    description: "Iterates on failures",
    icon: "🔄",
    color: "text-pink-400",
    status: "idle",
    progress: 0,
  },
  {
    key: "mcp_tools",
    label: "MCP Tools",
    description: "External integrations",
    icon: "🔌",
    color: "text-cyan-400",
    status: "idle",
    progress: 0,
  },
];

interface AgentPipelineProps {
  agents?: Partial<Record<string, { status: PipelineAgent["status"]; progress: number; currentTask?: string }> | null>;
}

export function AgentPipeline({ agents }: AgentPipelineProps) {
  return (
    <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6">
      <div className="flex items-center justify-between mb-6">
        <h3 className="font-semibold text-slate-100">Agent Pipeline</h3>
        <span className="text-xs font-medium text-slate-500 flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
          Live Status
        </span>
      </div>

      <div className="relative">
        {/* Connection line */}
        <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-800 -z-10" />

        {AGENTS.map((agent, index) => {
          const agentKey = agent.key as keyof typeof agents;
          const agentStatus = agents?.[agentKey]?.status ?? agent.status;
          const agentProgress = agents?.[agentKey]?.progress ?? agent.progress;
          const agentTask = agents?.[agentKey]?.currentTask ?? agent.currentTask;

          const isLast = index === AGENTS.length - 1;

          return (
            <div key={agent.key} className="relative flex flex-col items-center mb-6">
              {/* Node circle */}
              <div
                className={cn(
                  "w-12 h-12 rounded-full flex items-center justify-center font-bold text-white shadow-lg",
                  agentColor(agent.key).replace("text-", "bg-").replace("400", "20"),
                  agentStatus === "active" && "ring-4 ring-blue-500/30",
                  agentStatus === "completed" && "ring-4 ring-emerald-500/30",
                  agentStatus === "failed" && "ring-4 ring-red-500/30",
                )}
              >
                {agent.icon}
              </div>

              {/* Connector line to next agent */}
              {!isLast && (
                <div className="absolute top-[64px] left-1/2 bottom-[64px] w-[2px] bg-slate-700 -z-10" />
              )}

              {/* Agent info card */}
              <div className="mt-3 w-64 bg-slate-800/50 border border-slate-700/50 rounded-lg p-3 backdrop-blur-sm">
                <div className="flex items-center justify-between mb-1">
                  <span className={cn("text-xs font-bold", agent.color)}>
                    {agent.label}
                  </span>
                  <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-bold border ${
                    agentStatus === "idle"
                      ? "text-slate-500 border-slate-600"
                      : agentStatus === "active"
                      ? "text-blue-400 border-blue-500/50"
                      : agentStatus === "completed"
                      ? "text-emerald-400 border-emerald-500/50"
                      : agentStatus === "failed"
                      ? "text-red-400 border-red-500/50"
                      : "text-amber-400 border-amber-500/50"
                  }`}>
                    {agentStatus.charAt(0).toUpperCase() + agentStatus.slice(1)}
                  </span>
                </div>
                <div className="text-[10px] text-slate-400 mb-2">
                  {agent.description}
                </div>
                <div className="w-full h-1.5 bg-slate-700 rounded-full overflow-hidden mb-2">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${agentProgress}%`,
                      backgroundColor:
                        agentStatus === "active"
                          ? "var(--color-blue-500)"
                          : agentStatus === "completed"
                          ? "var(--color-emerald-500)"
                          : agentStatus === "failed"
                          ? "var(--color-red-500)"
                          : "var(--color-amber-500)",
                    }}
                  ></div>
                </div>
                {agentTask && (
                  <div className="text-[10px] text-slate-300 truncate">{agentTask}</div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Status summary */}
      <div className="mt-6 pt-6 border-t border-slate-800 grid grid-cols-2 gap-4">
        {[AGENTS[0], AGENTS[3], AGENTS[4], AGENTS[5]].map((agent) => {
          const agentStatus = agents?.[agent.key as keyof typeof agents]?.status ?? agent.status;
          return (
            <div key={agent.key} className="flex items-center gap-2">
              <div className={`w-2 h-2 rounded-full ${
                agentStatus === "active"
                  ? "bg-blue-400"
                  : agentStatus === "completed"
                  ? "bg-emerald-500"
                  : agentStatus === "failed"
                  ? "bg-red-500"
                  : "bg-slate-500"
              }`}></div>
              <span className="text-xs text-slate-300">{agent.label}</span>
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