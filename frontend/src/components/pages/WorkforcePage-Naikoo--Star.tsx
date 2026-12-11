import { Search, Globe, Target, Sparkles, Mail, Monitor, Activity } from "lucide-react";
import { HeroBanner } from "../ui/HeroBanner";
import { AgentCard } from "../ui/AgentCard";

const AGENT_DEFINITIONS = [
  {
    id: "project_manager",
    name: "Project Manager",
    desc: "Decomposes goals into task DAGs and replans on failure",
    Icon: Search,
    color: "#818cf8",
  },
  {
    id: "research_analyst",
    name: "Research Analyst",
    desc: "Web research, source gathering, and synthesis with citations",
    Icon: Globe,
    color: "#60a5fa",
  },
  {
    id: "software_engineer",
    name: "Software Engineer",
    desc: "Writes code and executes it in a secure Docker sandbox",
    Icon: Target,
    color: "#c4b5fd",
  },
  {
    id: "data_analyst",
    name: "Data Analyst",
    desc: "Analyzes datasets and produces charts and reports",
    Icon: Sparkles,
    color: "#34d399",
  },
  {
    id: "code_reviewer",
    name: "Code Reviewer",
    desc: "Independent static review for correctness, security, and quality",
    Icon: Mail,
    color: "#fbbf64",
  },
  {
    id: "qa_engineer",
    name: "QA Engineer",
    desc: "Runs tests and verifies acceptance criteria",
    Icon: Monitor,
    color: "#34d399",
  },
  {
    id: "orchestrator",
    name: "Orchestrator",
    desc: "Central workflow routing, scheduling, and approval gates",
    Icon: Activity,
    color: "#94a3b8",
  },
];

export default function WorkforcePage() {
  return (
    <div className="space-y-6">
      <HeroBanner
        title="AI Workforce"
        subtitle="Your team of specialist agents, ready to execute tasks across your projects."
        label="AI WORKFORCE"
      />

      <div className="agent-grid">
        {AGENT_DEFINITIONS.map((a) => (
          <AgentCard
            key={a.id}
            displayName={a.name}
            description={a.desc}
            status="available"
            icon={<a.Icon size={18} style={{ color: a.color }} />}
            color={a.color}
          />
        ))}
      </div>

      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3>Agent Capabilities</h3>
            <p>Each agent specializes in a different phase of the workflow.</p>
          </div>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {AGENT_DEFINITIONS.map((a) => (
            <div key={a.id} className="p-4 rounded-xl bg-[#141d31] border border-[#283650]">
              <div className="flex items-center gap-3 mb-3">
                <a.Icon size={20} style={{ color: a.color }} />
                <span className="font-semibold text-sm">{a.name}</span>
              </div>
              <p className="text-xs text-[#74839e]">{a.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
