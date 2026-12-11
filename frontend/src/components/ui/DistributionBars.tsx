import { cn } from "../../lib/utils";

interface DistributionItem {
  label: string;
  value: number;
  total: number;
  color: "purple" | "blue" | "teal" | "amber" | "green" | "red";
  onClick?: () => void;
}

interface DistributionBarsProps {
  total: number;
  items: DistributionItem[];
  className?: string;
}

const colorMap: Record<string, string> = {
  purple: "#a78bfa",
  blue: "#93c5fd",
  teal: "#34d399",
  amber: "#fbbf64",
  green: "#34d399",
  red: "#fb7185",
};

export function DistributionBars({
  total,
  items,
  className,
}: DistributionBarsProps) {
  return (
    <div className={cn("distribution-bars", className)}>
      {items.map((item) => {
        const pct = total > 0 ? (item.value / total) * 100 : 0;
        return (
          <div
            key={item.label}
            className="priority-bar"
            onClick={item.onClick}
            style={{ cursor: item.onClick ? "pointer" : "default" }}
          >
            <div>
              <span>{item.label}</span>
              <strong>{item.value}</strong>
            </div>
            <div className="bar-track">
              <i
                className={item.color}
                style={{
                  width: `${Math.max(0, Math.min(100, pct))}%`,
                  background: colorMap[item.color],
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
