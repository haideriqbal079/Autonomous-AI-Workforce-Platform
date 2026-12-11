import { cn } from "../../lib/utils";

interface PanelProps extends React.HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

export function Panel({
  className,
  title,
  subtitle,
  actions,
  children,
  ...props
}: PanelProps) {
  return (
    <div className={cn("panel", className)} {...props}>
      {title || subtitle || actions ? (
        <div className="panel-heading">
          {title || subtitle ? (
            <div>
              {title && <h3>{title}</h3>}
              {subtitle && <p>{subtitle}</p>}
            </div>
          ) : null}
          {actions && <div>{actions}</div>}
        </div>
      ) : null}
      <div className="mt-4">{children}</div>
    </div>
  );
}
