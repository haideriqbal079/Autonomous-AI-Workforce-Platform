import { useCallback, useEffect, useState } from "react";
import { Shield, CheckCircle2, ArrowUpRight, X } from "lucide-react";

export default function ReviewsPage() {
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      // Code reviews are produced by the Code Reviewer agent and stored as
      // artifacts with kind="review", accessible via workflow details.
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reviews");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const REVIEW_CATEGORIES = [
    { category: "correctness", label: "Correctness", color: "text-blue-400", desc: "Logic errors, incorrect implementations, edge cases" },
    { category: "security", label: "Security", color: "text-red-400", desc: "Vulnerabilities, insecure patterns, data exposure" },
    { category: "maintainability", label: "Maintainability", color: "text-amber-400", desc: "Code structure, readability, technical debt" },
    { category: "quality", label: "Quality", color: "text-purple-400", desc: "Best practices, naming, formatting, documentation" },
  ];

  const REVIEW_VERDICTS = [
    { verdict: "approved", label: "Approved", color: "text-emerald-400", desc: "Code passes review with no required changes" },
    { verdict: "approved_with_suggestions", label: "Approved with Suggestions", color: "text-blue-400", desc: "Code is acceptable; minor improvements recommended" },
    { verdict: "changes_requested", label: "Changes Requested", color: "text-amber-400", desc: "Issues must be addressed before proceeding" },
  ];

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ CODE REVIEW
          </div>
          <h1>Reviews</h1>
          <p>Code review findings, quality checks, and revision cycles from the Code Reviewer agent.</p>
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
            <h3 className="font-semibold text-slate-100">Review Categories</h3>
            <p>The Code Reviewer evaluates code across four dimensions.</p>
          </div>
        </div>
        <div className="p-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-14">
            {REVIEW_CATEGORIES.map((cat) => (
              <div key={cat.category} className="flex items-start gap-3">
                <div
                  className="w-10 h-10 rounded-xl flex items-center justify-center"
                  style={{ background: `${cat.color}15`, border: `1px solid ${cat.color}30` }}
                >
                  <Shield size={18} style={{ color: cat.color.replace("text-", "") }} />
                </div>
                <div>
                  <div className="font-semibold text-sm text-slate-200">{cat.label}</div>
                  <div className="text-xs text-slate-500">{cat.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Review Verdicts</h3>
            <p>Possible outcomes of a code review.</p>
          </div>
        </div>
        <div className="p-4">
          <div className="mcp-grid">
            {REVIEW_VERDICTS.map((v) => (
              <div key={v.verdict} className="mcp-card">
                <div className="mcp-card-header">
                  <div
                    className="mcp-icon"
                    style={{
                      background: `${v.color}15`,
                      color: v.color.replace("text-", ""),
                    }}
                  >
                    <CheckCircle2 size={18} />
                  </div>
                  <span className={`text-[10px] font-bold uppercase tracking-tighter px-2 py-1 rounded border ${v.color}`}>
                    {v.verdict}
                  </span>
                </div>
                <h3>{v.label}</h3>
                <p>{v.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Revision Cycle</h3>
            <p>How reviews feed back into the development workflow.</p>
          </div>
        </div>
        <div className="p-4 space-y-4">
          {[
            { step: "1", title: "Code Reviewer analyzes", desc: "Independent static review of generated code for correctness, security, and quality" },
            { step: "2", title: "Verdict issued", desc: "Approved, approved with suggestions, or changes requested" },
            { step: "3", title: "Revision triggered", desc: "Changes requested sends the task back to the Software Engineer" },
            { step: "4", title: "Re-execution", desc: "Engineer revises code; reviewer re-checks until approved" },
            { step: "5", title: "QA verification", desc: "QA Engineer runs tests against the final implementation" },
          ].map((item) => (
            <div key={item.step} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]">
              <span className="w-6 h-6 rounded-full bg-indigo-600 text-white text-xs font-bold flex items-center justify-center">
                {item.step}
              </span>
              <div className="flex-1 min-w-0">
                <div className="font-medium text-sm text-slate-200">{item.title}</div>
                <div className="text-xs text-slate-500">{item.desc}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
