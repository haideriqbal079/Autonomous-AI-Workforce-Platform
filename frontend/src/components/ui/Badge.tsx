import { cn } from "../../lib/utils";

type BadgeVariant = "pending" | "running" | "completed" | "failed" | "waiting" | "review";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  children: React.ReactNode;
}

const variantStyles: Record<BadgeVariant, string> = {
  pending: "bg-slate-500/10 text-slate-400 border border-slate-500/30",
  running: "bg-blue-500/10 text-blue-400 border border-blue-500/30 animate-pulse",
  completed: "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30",
  failed: "bg-red-500/10 text-red-400 border border-red-500/30",
  waiting: "bg-amber-500/10 text-amber-400 border border-amber-500/30",
  review: "bg-purple-500/10 text-purple-400 border border-purple-500/30",
};

export function Badge({ className, variant = "pending", children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold uppercase tracking-tighter transition-colors duration-200 border",
        variantStyles[variant],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ status, className }: { status: string; className?: string }) {
  const variantMap: Record<string, BadgeVariant> = {
    pending: "pending",
    ready: "pending",
    running: "running",
    review: "review",
    done: "completed",
    failed: "failed",
    cancelled: "pending",
    approved: "completed",
    rejected: "failed",
    waiting_approval: "waiting",
    planning: "pending",
    completed: "completed",
  };
  const variant = variantMap[status] ?? "pending";
  return <Badge variant={variant} className={className}>{statusLabel(status)}</Badge>;
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    pending: "Pending",
    ready: "Ready",
    running: "Running",
    review: "Review",
    done: "Completed",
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

export function AgentStatusBadge({ status }: { status: string }) {
  return <StatusBadge status={status} />;
}