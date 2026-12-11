import { cn } from "../../lib/utils";

interface HashLinkProps extends React.AnchorHTMLAttributes<HTMLAnchorElement> {
  to: string;
  children: React.ReactNode;
}

export function HashLink({ to, children, className, ...props }: HashLinkProps) {
  const handleClick = (event: React.MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    window.location.hash = to;
  };

  return (
    <a
      href={to}
      onClick={handleClick}
      className={cn("text-indigo-400 hover:text-indigo-300 transition-colors", className)}
      {...props}
    >
      {children}
    </a>
  );
}