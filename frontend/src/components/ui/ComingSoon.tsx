import { Sparkles } from "lucide-react";

interface ComingSoonProps {
  page: string;
  onBack: () => void;
}

export function ComingSoon({ page, onBack }: ComingSoonProps) {
  return (
    <section className="coming-soon">
      <div>
        <Sparkles size={30} />
      </div>
      <h2>{page}</h2>
      <p>
        This workspace module is part of the next development phase.
      </p>
      <button
        className="primary-btn"
        onClick={onBack}
      >
        Back to dashboard
      </button>
    </section>
  );
}
