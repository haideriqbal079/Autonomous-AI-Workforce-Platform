import { cn } from "../../lib/utils";

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  padded?: boolean;
  elevated?: boolean;
  interactive?: boolean;
}

export function Card({ className, padded = true, elevated = false, interactive = false, children, ...props }: CardProps) {
  return (
    <div
      className={cn(
        "bg-slate-900 border border-slate-700 rounded-2xl",
        padded && "p-6",
        elevated && "shadow-lg",
        interactive && "cursor-pointer transition-all duration-200",
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}

interface CardHeaderProps extends React.HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  actions?: React.ReactNode;
}

export function CardHeader({ className, title, subtitle, actions, ...props }: CardHeaderProps) {
  return (
    <div className={cn("flex items-center justify-between mb-4", className)} {...props}>
      <div>
        {title && <h3 className="font-semibold text-slate-50 text-sm tracking-tight">{title}</h3>}
        {subtitle && <p className="text-slate-400 text-xs mt-1">{subtitle}</p>}
      </div>
      {actions && <div className="ml-4">{actions}</div>}
    </div>
  );
}

export function CardBody({ className, children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn(className)} {...props}>{children}</div>;
}

export function CardFooter({ className, children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("mt-4 pt-4 border-t border-slate-800 flex items-center justify-between", className)} {...props}>
      {children}
    </div>
  );
}