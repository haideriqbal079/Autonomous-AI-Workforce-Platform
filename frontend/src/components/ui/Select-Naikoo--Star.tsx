import { cn } from "../../lib/utils";

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  error?: string;
  helper?: string;
}

export function Select({ className, label, error, helper, id, children, ...props }: SelectProps) {
  const selectId = id || label?.toLowerCase().replace(/\s+/g, "-");
  return (
    <div className="mb-4">
      {label && (
        <label
          htmlFor={selectId}
          className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5"
        >
          {label}
        </label>
      )}
      <select
        id={selectId}
        className={cn(
          "w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-white text-sm placeholder-[#74839e] focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all duration-150 appearance-none bg-[url('data:image/svg+xml;utf8,<svg%20xmlns=%22http://www.w3.org/2000/svg%22%20fill=%22none%22%20viewBox=%220%200%2024%2024%22%20stroke=%22%2394a3b8%22%20stroke-width=%222%22%3E%3Cpath%20stroke-linecap=%22round%22%20stroke-linejoin=%22round%22%20stroke-width=%222%22%20d=%22M19%209l-7%207-7-7%22%2F%3E%3C%2Fsvg%3E')]'] bg-no-repeat bg-right-2.5 bg-center",
          error && "border-red-500/50 focus:border-red-500 focus:ring-red-500/20",
          className,
        )}
        {...props}
      >
        {children}
      </select>
      {error && <p className="mt-1 text-xs text-red-400">{error}</p>}
      {helper && <p className="mt-1 text-xs text-[#74839e]">{helper}</p>}
    </div>
  );
}
