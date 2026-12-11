import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Badge } from "../../components/ui/Badge";

interface AgentDefinition {
  key: string;
  label: string;
  description: string;
  icon: string;
  color: string;
}

const AGENT_DEFINITIONS: AgentDefinition[] = [
  {
    key: "project_manager",
    label: "Project Manager",
    description: "Decomposes goals into task DAGs, creates execution plans, and replans on failure.",
    icon: "📋",
    color: "text-indigo-400",
  },
  {
    key: "research_analyst",
    label: "Research Analyst",
    description: "Performs web research, gathers sources, and synthesizes findings with citations.",
    icon: "🔍",
    color: "text-blue-400",
  },
  {
    key: "software_engineer",
    label: "Software Engineer",
    description: "Writes code and executes it in a secure Docker sandbox.",
    icon: "💻",
    color: "text-purple-400",
  },
  {
    key: "data_analyst",
    label: "Data Analyst",
    description: "Analyzes datasets with pandas and produces charts and reports.",
    icon: "📊",
    color: "text-teal-400",
  },
  {
    key: "code_reviewer",
    label: "Code Reviewer",
    description: "Performs independent static review for correctness, security, and quality.",
    icon: "🛡️",
    color: "text-amber-400",
  },
  {
    key: "qa_engineer",
    label: "QA Engineer",
    description: "Runs tests in the sandbox and verifies acceptance criteria.",
    icon: "✅",
    color: "text-emerald-400",
  },
  {
    key: "orchestrator",
    label: "Orchestrator",
    description: "Central workflow routing, scheduling, and approval gate management.",
    icon: "🔄",
    color: "text-slate-400",
  },
];

const WORKFLOW_STEPS = [
  { step: "1", title: "Project Manager", desc: "Creates a task DAG from your goal" },
  { step: "2", title: "DAG Scheduler", desc: "Organizes task dependencies and execution order" },
  { step: "3", title: "Approval Gate", desc: "Human reviews and approves the plan" },
  { step: "4", title: "Software Engineer", desc: "Writes code in the Docker sandbox" },
  { step: "5", title: "Code Reviewer", desc: "Reviews code quality and security" },
  { step: "6", title: "QA Engineer", desc: "Runs tests and verifies acceptance criteria" },
  { step: "7", title: "Revision Loop", desc: "Iterates on failed tests or reviews" },
  { step: "8", title: "MCP Tools", desc: "External integrations and tools" },
];

export default function AIWorkforceView() {
  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">AI Workforce</h1>
          <p className="text-slate-400">Meet your autonomous agent team</p>
        </div>
        <Button
          onClick={() => window.location.hash = "#/tasks"}
          variant="gradient-primary"
          size="sm"
        >
          Create Task
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {AGENT_DEFINITIONS.map((agent) => (
          <Card key={agent.key} className="p-5 group hover:border-indigo-500/50 transition-colors">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div className={cn("w-10 h-10 rounded-xl flex items-center justify-center text-white font-bold", agent.color.replace("text-", "bg-").replace("400", "20"))}>
                  {agent.icon}
                </div>
                <span className={cn("font-semibold text-sm", agent.color)}>{agent.label}</span>
              </div>
              <Badge variant="completed">Active</Badge>
            </div>
            <p className="text-sm text-slate-400 mb-4">{agent.description}</p>

            <div className="grid grid-cols-2 gap-3 mb-4">
              <div className="p-3 rounded-xl bg-slate-800/50 border border-slate-700">
                <div className="text-[10px] font-bold text-slate-500 uppercase tracking-tighter mb-1">Model</div>
                <div className="text-xs text-slate-300 truncate">openai/gpt-oss-120b</div>
              </div>
              <div className="p-3 rounded-xl bg-slate-800/50 border border-slate-700">
                <div className="text-[10px] font-bold text-slate-500 uppercase tracking-tighter mb-1">Status</div>
                <div className="text-xs font-medium" style={{ color: "var(--color-emerald-500)" }}>
                  Ready
                </div>
              </div>
            </div>

            <Button
              onClick={() => window.location.hash = "#/tasks"}
              variant="outline"
              size="sm"
              fullWidth
            >
              Assign Task
            </Button>
          </Card>
        ))}
      </div>

      <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6">
        <h3 className="font-semibold text-slate-100 mb-4">How Agents Work Together</h3>
        <div className="space-y-3">
          {WORKFLOW_STEPS.map((item) => (
            <div key={item.step} className="flex items-center gap-3">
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

function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}