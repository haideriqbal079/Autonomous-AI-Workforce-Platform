import { useCallback, useEffect, useState } from "react";
import {
  api,
  type ApprovalListResponse,
  type ApprovalRead,
} from "../../api/client";

const ACTION_LABELS: Record<string, string> = {
  plan_approval: "Plan approval",
  failure_escalation: "Failure escalation",
};

const STATUS_COLORS: Record<string, string> = {
  pending: "#0a58ca",
  approved: "green",
  rejected: "crimson",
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
  const [busyId, setBusyId] = useState<string | null>(null);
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

  async function decide(approval: ApprovalRead, decision: "approved" | "rejected"): Promise<void> {
    setBusyId(approval.id);
    try {
      await api.decideApproval(approval.id, { decision, reason: reasonDraft || undefined });
      setReasonDraft("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed");
    } finally {
      setBusyId(null);
    }
  }

  const pending = (list?.items ?? []).filter((a) => a.status === "pending");
  const decided = (list?.items ?? []).filter((a) => a.status !== "pending");

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 720, margin: "2rem auto", padding: "0 1rem" }}>
      <button type="button" onClick={onBack}>← Projects</button>

      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}

      <h1>Approval inbox</h1>
      <p style={{ color: "#555" }}>
        Pending decisions park their workflows in <em>waiting_approval</em>; deciding one releases
        the worker to resume.
      </p>

      {reasonDraft !== "" && (
        <p>
          Reason for next decision:{" "}
          <input
            value={reasonDraft}
            onChange={(event) => setReasonDraft(event.target.value)}
            placeholder="optional"
          />
          <button type="button" onClick={() => setReasonDraft("")}>clear</button>
        </p>
      )}

      {list === null ? (
        <p>Loading approvals…</p>
      ) : (
        <>
          <section>
            <h2>Pending ({pending.length})</h2>
            {pending.length === 0 ? (
              <p>Nothing waiting for a decision.</p>
            ) : (
              <ul>
                {pending.map((approval) => (
                  <li key={approval.id}>
                    <strong>{ACTION_LABELS[approval.action] ?? approval.action}</strong>{" "}
                    <span style={{ color: STATUS_COLORS[approval.status] }}>{approval.status}</span>{" "}
                    · requested {new Date(approval.requested_at).toLocaleString()}
                    <div>
                      <a href={`#/workflows/${approval.workflow_id}`}>open workflow</a>
                    </div>
                    {approval.payload_ref && (
                      <div style={{ color: "#555", wordBreak: "break-all" }}>
                        {approval.payload_ref}
                      </div>
                    )}
                    {canDecide ? (
                      <p>
                        <button
                          type="button"
                          onClick={() => void decide(approval, "approved")}
                          disabled={busyId === approval.id}
                        >
                          Approve
                        </button>{" "}
                        <button
                          type="button"
                          onClick={() => void decide(approval, "rejected")}
                          disabled={busyId === approval.id}
                        >
                          Reject
                        </button>
                      </p>
                    ) : (
                      <p style={{ color: "#666" }}>
                        A manager or administrator must decide this approval.
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          {decided.length > 0 && (
            <section>
              <h2>Decided ({decided.length})</h2>
              <ul>
                {decided.map((approval) => (
                  <li key={approval.id}>
                    <strong>{ACTION_LABELS[approval.action] ?? approval.action}</strong>{" "}
                    <span style={{ color: STATUS_COLORS[approval.status] }}>{approval.status}</span>
                    {approval.reason ? <> — “{approval.reason}”</> : null}{" "}
                    <span style={{ color: "#555" }}>
                      {approval.decided_at && new Date(approval.decided_at).toLocaleString()}
                    </span>
                    <div>
                      <a href={`#/workflows/${approval.workflow_id}`}>open workflow</a>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </main>
  );
}
