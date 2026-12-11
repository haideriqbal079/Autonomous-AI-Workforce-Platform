import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { Panel } from "./Panel";

interface ChartData {
  day: string;
  leads: number;
}

interface ChartPanelProps {
  title: string;
  subtitle: string;
  data: ChartData[];
  totalLabel: string;
  totalValue: number | string;
  className?: string;
}

export function ChartPanel({
  title,
  subtitle,
  data,
  totalLabel,
  totalValue,
  className,
}: ChartPanelProps) {
  return (
    <Panel title={title} subtitle={subtitle} className={className}>
      <div className="chart-total">
        {totalValue}
        <small>{totalLabel}</small>
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={data}
            margin={{ top: 10, right: 30, left: 0, bottom: 0 }}
          >
            <defs>
              <linearGradient id="leadFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#8977ff" stopOpacity={0.35} />
                <stop offset="100%" stopColor="#8977ff" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#293047" strokeDasharray="3 5" vertical={false} />
            <XAxis
              dataKey="day"
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#858eaa", fontSize: 11 }}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#858eaa", fontSize: 11 }}
              allowDecimals={false}
            />
            <Tooltip
              contentStyle={{
                background: "#171d30",
                border: "1px solid #343c55",
                borderRadius: 9,
                color: "#fff",
              }}
            />
            <Area
              type="monotone"
              dataKey="leads"
              stroke="#9482ff"
              strokeWidth={3}
              fill="url(#leadFill)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}
