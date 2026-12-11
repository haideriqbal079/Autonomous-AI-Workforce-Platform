import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  type ApprovalListResponse,
  type ApprovalRead,
} from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Badge } from "../../components/ui/Badge";
import { truncateAddress } from "../../lib/utils";

const ACTION_LABELS: Record<string, string> = {
  plan_approval: "Plan Approval",
  failure_escalation: "Failure Escalation",
};



export default function ApprovalsView({
  onBack,
  canDecide = true,
}: {
  onBack: () => void;
  canDecide?: boolean;
}) {
  const [list, setList] = useState<ApprovalListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set());
  const [selectedApprovalId, setSelectedApprovalId] = useState<string | null>(null);
  const [selectedDecision, setSelectedDecision] = useState<"approved" | "rejected" | null>(null);
  const [reasonDraft, setReasonDraft] = useState("");

  const refresh = useCallback(async () => {
    try {
      setList(await api.listApprovals());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load approvals");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function decide(approvalId: string, decision: "approved" | "rejected"): Promise<void> {
    setBusyIds((prev) => new Set([...prev, approvalId]));
    try {
      await api.decideApproval(approvalId, { decision, reason: reasonDraft || undefined });
      setReasonDraft("");
      setSelectedApprovalId(null);
      setSelectedDecision(null);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed");
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(approvalId);
        return next;
      });
    }
  }

  const pending = (list?.items ?? []).filter((a) => a.status === "pending");
  const decided = (list?.items ?? []).filter((a) => a.status !== "pending");

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Approval Center</h1>
          <p className="text-slate-400">Human-in-the-loop decisions for your AI workflows</p>
        </div>
        <Button onClick={onBack} variant="outline" size="sm">
          ← Back
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Pending Approvals Section */}
      <Card className="p-0">
        <div className="p-6 border-b border-slate-800">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-semibold text-slate-100">Pending Decisions</h3>
              <p className="text-sm text-slate-500">
                {pending.length} workflow{pending.length > 1 ? "s" : ""} awaiting your input
              </p>
            </div>
            <Badge variant={pending.length > 0 ? "waiting" : "completed"}>
              {pending.length} pending
            </Badge>
          </div>
        </div>
        <div className="p-6">
          {list === null ? (
            <div className="h-48 flex items-center justify-center text-slate-500">
              Loading approvals…
            </div>
          ) : pending.length === 0 ? (
            <div className="text-center py-10">
              <div className="w-16 h-16 rounded-2xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center text-3xl mx-auto mb-4">
                ✅
              </div>
              <h4 className="font-semibold text-slate-200">Nothing waiting for decision</h4>
              <p className="text-slate-500 text-sm">All workflows are proceeding without interruption.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {pending.map((approval) => (
                <ApprovalCard
                  key={approval.id}
                  approval={approval}
                  canDecide={canDecide}
                  busy={busyIds.has(approval.id)}
                  isSelected={selectedApprovalId === approval.id}
                  selectedDecision={selectedDecision}
                  onSelect={() => setSelectedApprovalId(approval.id)}
                  onDecisionChange={(d: "approved" | "rejected") => setSelectedDecision(d)}
                />
              ))}
            </div>
          )}
        </div>
      </Card>

      {/* Decision Panel */}
      {selectedApprovalId && pending.some((a) => a.id === selectedApprovalId) && (
        <Card className="mt-6">
          <div className="p-6">
            <h3 className="font-semibold text-slate-100 mb-4">Make Decision</h3>
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-2">
                  Action
                </label>
                <div className="flex gap-2">
                  <Button
                    variant={selectedDecision === "approved" ? "primary" : "outline"}
                    size="sm"
                    onClick={() => setSelectedDecision("approved")}
                    disabled={!selectedApprovalId}
                  >
                    Approve
                  </Button>
                  <Button
                    variant={selectedDecision === "rejected" ? "primary" : "outline"}
                    size="sm"
                    onClick={() => setSelectedDecision("rejected")}
                    disabled={!selectedApprovalId}
                  >
                    Reject
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSelectedApprovalId(null);
                      setSelectedDecision(null);
                      setReasonDraft("");
                    }}
                  >
                    Cancel
                  </Button>
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-2">
                  Reason (optional)
                </label>
                <textarea
                  value={reasonDraft}
                  onChange={(e) => setReasonDraft(e.target.value)}
                  rows={3}
                  className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                  placeholder="Add context for your decision..."
                />
              </div>
              <Button
                onClick={() => {
                  const approval = pending.find((a) => a.id === selectedApprovalId);
                  if (approval && selectedDecision) {
                    void decide(approval.id, selectedDecision);
                  }
                }}
                variant="gradient-primary"
                size="sm"
                fullWidth
                disabled={!selectedDecision || !selectedApprovalId}
              >
                Apply Decision
              </Button>
            </div>
          </div>
        </Card>
      )}

      {/* Decision History */}
      {decided.length > 0 && (
        <Card className="mt-6">
          <div className="p-6 border-b border-slate-800">
            <h3 className="font-semibold text-slate-100">Decision History</h3>
          </div>
          <div className="p-6">
            <div className="space-y-3">
              {decided.map((approval) => (
                <div key={approval.id} className="flex items-center gap-3 p-3 rounded-xl bg-slate-800/50 border border-slate-700/50">
                  <div className={cn(
                    "w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold",
                    approval.status === "approved" ? "bg-emerald-900/30 text-emerald-400" : "bg-red-900/30 text-red-400"
                  )}>
                    {approval.status === "approved" ? "✓" : "✗"}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium text-sm text-slate-200">
                      {ACTION_LABELS[approval.action] ?? approval.action}
                    </div>
                    <div className="text-xs text-slate-500">
                      {approval.reason ? `"${approval.reason}"` : "No reason provided"}
                      • {new Date(approval.decided_at || approval.requested_at).toLocaleString()}
                    </div>
                  </div>
                  <Badge variant={approval.status === "approved" ? "completed" : "failed"}>
                    {approval.status}
                  </Badge>
                  <Link
                    to={`/workflows/${approval.workflow_id}`}
                    className="text-xs text-indigo-400 hover:text-indigo-300"
                  >
                    View workflow →
                  </Link>
                </div>
              ))}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

function ApprovalCard({
  approval,
  canDecide,
  busy,
  isSelected,
  selectedDecision,
  onSelect,
  onDecisionChange,
}: {
  approval: ApprovalRead;
  canDecide: boolean;
  busy: boolean;
  isSelected: boolean;
  selectedDecision: "approved" | "rejected" | null;
  onSelect: () => void;
  onDecisionChange: (d: "approved" | "rejected") => void;
}) {
  return (
    <div
      className={cn(
        "p-4 rounded-xl border transition-all duration-200 cursor-pointer",
        isSelected
          ? "bg-indigo-500/10 border-indigo-500/50"
          : "bg-slate-800/50 border-slate-700/50 hover:border-slate-600",
      )}
      onClick={onSelect}
    >
      <div className="flex items-start justify-between mb-2">
        <div className="flex items-center gap-2">
          <Badge variant="pending">{ACTION_LABELS[approval.action] ?? approval.action}</Badge>
          <Badge variant="waiting">Pending</Badge>
        </div>
        <span className="text-[10px] text-slate-500">{truncateAddress(approval.workflow_id)}</span>
      </div>
      <div className="text-sm text-slate-300 mb-3 line-clamp-2">
        {approval.payload_ref ? approval.payload_ref.slice(0, 120) : "No details available"}
      </div>
      <div className="text-xs text-slate-500 mb-3">
        Requested {new Date(approval.requested_at).toLocaleString()}
      </div>

      {canDecide && !busy ? (
        <div className="flex gap-2">
          <Button
            variant={selectedDecision === "approved" ? "primary" : "outline"}
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              onDecisionChange("approved");
            }}
          >
            Approve
          </Button>
          <Button
            variant={selectedDecision === "rejected" ? "primary" : "outline"}
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              onDecisionChange("rejected");
            }}
          >
            Reject
          </Button>
        </div>
      ) : canDecide && busy ? (
        <Button variant="outline" size="sm" disabled>
          Processing…
        </Button>
      ) : (
        <p className="text-xs text-slate-500">Manager approval required</p>
      )}
    </div>
  );
}

function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(" ");
}