import { useCallback, useEffect, useState } from "react";
import { FileCode, FileText, PieChart, Activity, ArrowUpRight, X } from "lucide-react";

const ARTIFACT_KINDS = [
  { kind: "code_file", label: "Code File", icon: FileCode, desc: "Generated source code files" },
  { kind: "report", label: "Report", icon: FileText, desc: "Analysis and research reports" },
  { kind: "review", label: "Code Review", icon: PieChart, desc: "Code review findings and feedback" },
  { kind: "qa_report", label: "QA Report", icon: Activity, desc: "Quality assurance test results" },
  { kind: "data", label: "Data Artifact", icon: PieChart, desc: "Dataset outputs and analysis data" },
  { kind: "other", label: "Other", icon: Activity, desc: "Miscellaneous execution outputs" },
];

export default function ArtifactsPage() {
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      // Artifacts are accessed through workflow details via GET /api/workflows/{id}
      // This page provides an overview of artifact types available in the platform
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load artifacts");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ EXECUTION OUTPUTS
          </div>
          <h1>Artifacts</h1>
          <p>Generated code, files, reports, and execution outputs from agent runs.</p>
        </div>
        <div className="heading-buttons">
          <button
            className="secondary-btn"
            onClick={() => void load()}
          >
            <ArrowUpRight size={15} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="error-message">
          {error}
          <button onClick={() => setError("")}>
            <X size={16} />
          </button>
        </div>
      )}

      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Artifact Types</h3>
            <p>Artifacts are produced by agents during workflow execution and accessed through workflow details.</p>
          </div>
        </div>
        <div className="p-4">
          <div className="mcp-grid">
            {ARTIFACT_KINDS.map((item) => (
              <div key={item.kind} className="mcp-card">
                <div className="mcp-card-header">
                  <div
                    className="mcp-icon"
                    style={{
                      background: "rgba(99, 102, 241, 0.15)",
                      color: "#818cf8",
                    }}
                  >
                    <item.icon size={18} />
                  </div>
                  <span className="text-[10px] font-bold uppercase tracking-tighter text-indigo-400 bg-indigo-500/10 border border-indigo-500/20 px-2 py-1 rounded">
                    {item.kind}
                  </span>
                </div>
                <h3>{item.label}</h3>
                <p>{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">How to View Artifacts</h3>
            <p>Artifacts are linked to specific workflows and agent runs.</p>
          </div>
        </div>
        <div className="p-4 space-y-4">
          <div className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center text-indigo-400 border border-indigo-500/30">
              <FileCode size={16} />
            </div>
            <div className="flex-1 min-w-0">
              <div className="font-medium text-sm text-slate-200">Open a workflow</div>
              <div className="text-xs text-slate-500">Go to Dashboard → Recent Projects, or AI Workforce, and select a workflow.</div>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center text-indigo-400 border border-indigo-500/30">
              <ArrowUpRight size={16} />
            </div>
            <div className="flex-1 min-w-0">
              <div className="font-medium text-sm text-slate-200">View artifact details</div>
              <div className="text-xs text-slate-500">Within a workflow, each artifact shows its path, kind, version, and producing agent.</div>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center text-indigo-400 border border-indigo-500/30">
              <Activity size={16} />
            </div>
            <div className="flex-1 min-w-0">
              <div className="font-medium text-sm text-slate-200">Download or view content</div>
              <div className="text-xs text-slate-500">Artifact content and diffs are available through the workflow detail view for code files, reports, and reviews.</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
