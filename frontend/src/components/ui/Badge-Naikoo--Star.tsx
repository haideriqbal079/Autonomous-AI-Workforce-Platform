import { cn } from "../../lib/utils";

type BadgeVariant = "pending" | "running" | "completed" | "failed" | "waiting" | "review" | "approved" | "rejected";

const variantStyles: Record<BadgeVariant, string> = {
  pending: "bg-[#74839e]/10 text-[#74839e] border border-[#74839e]/30",
  running: "bg-[#818cf8]/10 text-[#818cf8] border border-[#818cf8]/30 animate-pulse",
  completed: "bg-[#34d399]/10 text-[#34d399] border border-[#34d399]/30",
  failed: "bg-[#fb7185]/10 text-[#fb7185] border border-[#fb7185]/30",
  waiting: "bg-[#fbbf64]/10 text-[#fbbf64] border border-[#fbbf64]/30",
  review: "bg-[#a78bfa]/10 text-[#a78bfa] border border-[#a78bfa]/30",
  approved: "bg-[#34d399]/10 text-[#34d399] border border-[#34d399]/30",
  rejected: "bg-[#fb7185]/10 text-[#fb7185] border border-[#fb7185]/30",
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
    rejected: "rejected",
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

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  children: React.ReactNode;
}
