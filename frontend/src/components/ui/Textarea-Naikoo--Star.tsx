import { cn } from "../../lib/utils";

interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  error?: string;
  helper?: string;
}

export function Textarea({ className, label, error, helper, id, ...props }: TextareaProps) {
  const textareaId = id || label?.toLowerCase().replace(/\s+/g, "-");
  return (
    <div className="mb-4">
      {label && (
        <label
          htmlFor={textareaId}
          className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5"
        >
          {label}
        </label>
      )}
      <textarea
        id={textareaId}
        className={cn(
          "w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-white text-sm placeholder-[#74839e] focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all duration-150 resize-none",
          error && "border-red-500/50 focus:border-red-500 focus:ring-red-500/20",
          className,
        )}
        {...props}
      />
      {error && <p className="mt-1 text-xs text-red-400">{error}</p>}
      {helper && <p className="mt-1 text-xs text-[#74839e]">{helper}</p>}
    </div>
  );
}
