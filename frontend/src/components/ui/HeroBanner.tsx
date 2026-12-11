import { Target, Sparkles, Building2, CircleCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "../../lib/utils";

interface HeroBannerProps {
  title: string;
  subtitle: string;
  label?: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

export function HeroBanner({
  title,
  subtitle,
  label = "AI-POWERED BUSINESS DEVELOPMENT",
  actionLabel = "Start discovering",
  onAction,
  className,
}: HeroBannerProps) {
  const [orbitX, setOrbitX] = useState(0);
  const [orbitY, setOrbitY] = useState(0);

  useEffect(() => {
    const handleMove = (e: MouseEvent) => {
      const x = (e.clientX / window.innerWidth) * 30 - 15;
      const y = (e.clientY / window.innerHeight) * 30 - 15;
      setOrbitX(x);
      setOrbitY(y);
    };
    window.addEventListener("mousemove", handleMove);
    return () => window.removeEventListener("mousemove", handleMove);
  }, []);

  return (
    <section className={cn("hero-banner", className)}>
      <div className="hero-text">
        <div className="hero-label">
          <Sparkles size={14} />
          {label}
        </div>
        <h2>
          {title} <span>{title.split(" ")[0]}</span>
        </h2>
        <p>{subtitle}</p>
        {actionLabel && onAction && (
          <button onClick={onAction}>
            {actionLabel}
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M5 12h14" />
              <path d="m12 5 7 7-7 7" />
            </svg>
          </button>
        )}
      </div>
      <div
        className="hero-visual"
        style={{ transform: `translate(${orbitX}px, ${orbitY}px)` }}
      >
        <div className="hero-target">
          <Target size={55} />
        </div>
        <div className="hero-orbit orbit-a" />
        <div className="hero-orbit orbit-b" />
        <div className="floating-card float-a">
          <Building2 size={17} />
          Company discovery
          <CircleCheck size={15} />
        </div>
        <div className="floating-card float-b">
          <Sparkles size={17} />
          AI qualification
          <CircleCheck size={15} />
        </div>
      </div>
    </section>
  );
}
