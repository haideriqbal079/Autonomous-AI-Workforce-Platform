const AGENTS = [
  { key: "project_manager", label: "Project Manager", icon: "📋", color: "text-indigo-400", desc: "Decomposes goals into task DAGs and replans on failure" },
  { key: "research_analyst", label: "Research Analyst", icon: "🔍", color: "text-blue-400", desc: "Web research, source gathering, and synthesis with citations" },
  { key: "software_engineer", label: "Software Engineer", icon: "💻", color: "text-purple-400", desc: "Writes code and executes it in a secure Docker sandbox" },
  { key: "data_analyst", label: "Data Analyst", icon: "📊", color: "text-teal-400", desc: "Analyzes datasets and produces charts and reports" },
  { key: "code_reviewer", label: "Code Reviewer", icon: "🛡️", color: "text-amber-400", desc: "Independent static review for correctness, security, and quality" },
  { key: "qa_engineer", label: "QA Engineer", icon: "✅", color: "text-emerald-400", desc: "Runs tests and verifies acceptance criteria" },
  { key: "orchestrator", label: "Orchestrator", icon: "🔄", color: "text-slate-400", desc: "Central workflow routing, scheduling, and approval gate management" }
];

interface WorkforcePageProps {
  setPage: (page: string) => void;
}

export default function WorkforcePage({ setPage }: WorkforcePageProps) {
  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">AI Workforce</h1>
          <p className="text-slate-400 text-sm">Meet your autonomous agent team</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {AGENTS.map((agent) => (
          <div key={agent.key} className="panel p-5 group hover:border-indigo-500/50 transition-colors" style={{ borderColor: "var(--border)" }}>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div className={`w-10 h-10 rounded-xl flex items-center justify-center text-white font-bold ${agent.color.replace("text-", "bg-").replace("400", "20")}`}>
                  {agent.icon}
                </div>
                <span className={`font-semibold text-sm ${agent.color}`}>{agent.label}</span>
              </div>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border bg-emerald-500/10 text-emerald-400 border-emerald-500/30">Active</span>
            </div>
            <p className="text-sm text-slate-400 mb-4">{agent.desc}</p>
            <div className="grid grid-cols-2 gap-3 mb-4">
              <div className="p-3 rounded-xl bg-[#141d31] border border-[#283650]">
                <div className="text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter mb-1">Model</div>
                <div className="text-xs text-slate-300 truncate">openai/gpt-oss-120b</div>
              </div>
              <div className="p-3 rounded-xl bg-[#141d31] border border-[#283650]">
                <div className="text-[10px] font-bold text-[#9ba9c1] uppercase tracking-tighter mb-1">Status</div>
                <div className="text-xs font-medium" style={{ color: "var(--color-emerald-500)" }}>Ready</div>
              </div>
            </div>
            <button
              onClick={() => setPage(`Generate Task:${agent.key}`)}
              className="w-full px-4 py-2 rounded-lg border border-[#283650] text-xs font-semibold text-slate-300 hover:bg-[#1e293b] hover:border-[#53618a] transition-colors"
            >
              Assign Task
            </button>
          </div>
        ))}
      </div>

      <div className="bg-[#141d31] border border-[#283650] rounded-2xl p-6">
        <h3 className="font-semibold text-slate-100 mb-4">How Agents Work Together</h3>
        <div className="space-y-3">
          {[
            { step: "1", title: "Project Manager", desc: "Creates a task DAG from your goal" },
            { step: "2", title: "DAG Scheduler", desc: "Organizes task dependencies and execution order" },
            { step: "3", title: "Approval Gate", desc: "Human reviews and approves the plan" },
            { step: "4", title: "Specialist Agents", desc: "Execute tasks in the Docker sandbox" },
            { step: "5", title: "Code Reviewer", desc: "Reviews code quality and security" },
            { step: "6", title: "QA Engineer", desc: "Runs tests and verifies acceptance criteria" },
            { step: "7", title: "Revision Loop", desc: "Iterates on failed tests or reviews" }
          ].map((item) => (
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
