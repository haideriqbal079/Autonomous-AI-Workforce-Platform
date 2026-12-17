import { useCallback, useEffect, useState } from "react";
import { CircleCheck } from "lucide-react";
import { api, type ApprovalListResponse, type ApprovalRead } from "../../api";

const ACTION_LABELS: Record<string, string> = {
  plan_approval: "Plan Approval",
  failure_escalation: "Failure Escalation"
};

export default function ApprovalsPage() {
  const [list, setList] = useState<ApprovalRead[]>([]);
  const [error, setError] = useState("");
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDecision, setSelectedDecision] = useState<"approved" | "rejected" | null>(null);
  const [reasonDraft, setReasonDraft] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await api<ApprovalListResponse>("/api/approvals");
      setList(data.items || []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load approvals");
    }
  }, []);

  useEffect(() => {
    void load();
    const interval = window.setInterval(() => { void load(); }, 5000);
    return () => window.clearInterval(interval);
  }, [load]);

  async function decide(id: string, decision: "approved" | "rejected") {
    setBusyIds((prev) => new Set([...prev, id]));
    try {
      await api(`/api/approvals/${id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, reason: reasonDraft || undefined })
      });
      setReasonDraft("");
      setSelectedId(null);
      setSelectedDecision(null);
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed");
      // The API may persist a decision before a queue handoff fails. Reload so
      // the inbox reflects the server's actual state instead of stale pending.
      void load();
    } finally {
      setBusyIds((prev) => { const next = new Set(prev); next.delete(id); return next; });
    }
  }

  const pending = list.filter((a) => a.status === "pending");
  const decided = list.filter((a) => a.status !== "pending");

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Approval Center</h1>
          <p className="text-slate-400 text-sm">Human-in-the-loop decisions for your AI workflows</p>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm mb-4">
          {error}
        </div>
      )}

      {/* Pending Approvals */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Pending Decisions</h3>
            <p className="text-slate-500 text-sm">
              {pending.length} workflow{pending.length > 1 ? "s" : ""} awaiting your input
            </p>
          </div>
        </div>
        <div className="p-4">
          {list.length === 0 ? (
            <div className="text-center py-10">
              <div className="w-12 h-12 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center text-2xl mx-auto mb-4">
                <CircleCheck size={24} />
              </div>
              <h4 className="font-semibold text-slate-200">Nothing waiting for decision</h4>
              <p className="text-slate-500 text-sm">All workflows are proceeding without interruption.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {pending.map((approval) => (
                <div
                  key={approval.id}
                  className={`p-4 rounded-xl border transition-all duration-200 cursor-pointer ${selectedId === approval.id ? "bg-indigo-500/10 border-indigo-500/50" : "bg-[#141d31] border-[#283650]/50 hover:border-[#53618a]"}`}
                  onClick={() => setSelectedId(approval.id)}
                >
                  <div className="flex items-start justify-between mb-2">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border bg-amber-500/10 text-amber-400 border-amber-500/30">
                        {ACTION_LABELS[approval.action] ?? approval.action}
                      </span>
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-tighter border bg-[#334155]/10 text-slate-400 border-[#334155]/30">Pending</span>
                    </div>
                    <span className="text-[10px] text-slate-500">{approval.workflow_id.slice(0, 8)}…</span>
                  </div>
                  <div className="text-sm text-slate-300 mb-3 line-clamp-3">
                    {approvalSummary(approval)}
                  </div>
                  <div className="text-xs text-slate-500 mb-3">
                    Requested {new Date(approval.requested_at).toLocaleString()}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={(e) => { e.stopPropagation(); void decide(approval.id, "approved"); }}
                      className={`px-3 py-1.5 rounded text-xs font-bold transition-all ${selectedDecision === "approved" ? "bg-indigo-500 text-white" : "bg-transparent text-slate-400 border border-[#334155]"}`}
                      disabled={busyIds.has(approval.id)}
                    >
                      {busyIds.has(approval.id) ? "Processing…" : "Approve"}
                    </button>
                    <button
                      onClick={(e) => { e.stopPropagation(); void decide(approval.id, "rejected"); }}
                      className={`px-3 py-1.5 rounded text-xs font-bold transition-all ${selectedDecision === "rejected" ? "bg-red-500 text-white" : "bg-transparent text-slate-400 border border-[#334155]"}`}
                      disabled={busyIds.has(approval.id)}
                    >
                      {busyIds.has(approval.id) ? "Processing…" : "Reject"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Decision Panel */}
      {selectedId && pending.some((a) => a.id === selectedId) && (
        <div className="panel mt-4 p-4">
          <h3 className="font-semibold text-slate-100 mb-4">Make Decision</h3>
          <div className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-2">Action</label>
              <div className="flex gap-2">
                <button
                  onClick={() => setSelectedDecision("approved")}
                  className={`px-4 py-2 rounded-lg text-xs font-bold transition-all ${selectedDecision === "approved" ? "bg-indigo-500 text-white" : "bg-transparent text-slate-300 border border-[#334155] hover:bg-[#1e293b]"}`}
                >
                  Approve
                </button>
                <button
                  onClick={() => setSelectedDecision("rejected")}
                  className={`px-4 py-2 rounded-lg text-xs font-bold transition-all ${selectedDecision === "rejected" ? "bg-red-500 text-white" : "bg-transparent text-slate-300 border border-[#334155] hover:bg-[#1e293b]"}`}
                >
                  Reject
                </button>
                <button
                  onClick={() => { setSelectedId(null); setSelectedDecision(null); setReasonDraft(""); }}
                  className="px-4 py-2 rounded-lg text-xs font-bold transition-all bg-transparent text-slate-500 hover:bg-[#1e293b]"
                >
                  Cancel
                </button>
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-2">Reason (optional)</label>
              <textarea
                value={reasonDraft}
                onChange={(e) => setReasonDraft(e.target.value)}
                rows={3}
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                placeholder="Add context for your decision…"
              />
            </div>
            <button
              onClick={() => {
                const approval = pending.find((a) => a.id === selectedId);
                if (approval && selectedDecision) {
                  void decide(approval.id, selectedDecision);
                }
              }}
              className="w-full mt-4 px-4 py-2 rounded-lg bg-indigo-500 text-white text-xs font-bold hover:bg-indigo-400 disabled:opacity-50"
              disabled={!selectedDecision || !selectedId || busyIds.has(selectedId)}
            >
              {busyIds.has(selectedId) ? "Processing…" : "Apply Decision"}
            </button>
          </div>
        </div>
      )}

      {/* Decision History */}
      {decided.length > 0 && (
        <div className="panel mt-4 p-4">
          <div className="panel-heading">
            <div>
              <h3 className="font-semibold text-slate-100">Decision History</h3>
            </div>
          </div>
          <div className="p-4 space-y-3">
            {decided.map((approval) => (
              <div key={approval.id} className="flex items-center gap-3 p-3 rounded-xl bg-[#141d31] border border-[#283650]/50">
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold ${approval.status === "approved" ? "bg-emerald-900/30 text-emerald-400" : "bg-red-900/30 text-red-400"}`}>
                  {approval.status === "approved" ? "✓" : "✗"}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-sm text-slate-200">{ACTION_LABELS[approval.action] ?? approval.action}</div>
                  <div className="text-xs text-slate-500">
                    {approval.reason ? `"${approval.reason}"` : "No reason provided"} • {new Date(approval.decided_at || approval.requested_at).toLocaleString()}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function approvalSummary(approval: ApprovalRead): string {
  const reference = approval.payload_ref?.trim();
  if (!reference) return "No details available";
  if (approval.action !== "failure_escalation") return reference.slice(0, 240);
  try {
    const payload: unknown = JSON.parse(reference);
    if (typeof payload !== "object" || payload === null) return reference.slice(0, 240);
    const record = payload as Record<string, unknown>;
    const blocked = Array.isArray(record.blocked_gates) ? record.blocked_gates : [];
    const failed = Array.isArray(record.failed_tasks) ? record.failed_tasks : [];
    const details = [
      ...blocked.map((value) => {
        if (typeof value !== "object" || value === null) return "";
        const gate = value as Record<string, unknown>;
        return [gate.title, gate.reason].filter((item): item is string => typeof item === "string" && item.length > 0).join(": ");
      }),
      ...failed.map((value) => {
        if (typeof value !== "object" || value === null) return "";
        const task = value as Record<string, unknown>;
        return [task.title, task.error].filter((item): item is string => typeof item === "string" && item.length > 0).join(": ");
      }),
    ].filter(Boolean);
    return details.length > 0 ? details.join(" • ").slice(0, 500) : reference.slice(0, 240);
  } catch {
    return reference.slice(0, 240);
  }
}
