// frontend/src/components/ChartCard.tsx

import type { ReactNode } from "react";

interface Props {
  title: string;
  subtitle?: string;
  children: ReactNode;
  right?: ReactNode;
}

export default function ChartCard({ title, subtitle, children, right }: Props) {
  return (
    <section className="glass-panel rounded-3xl p-5">
      <div className="mb-4 flex flex-col justify-between gap-3 md:flex-row md:items-start">
        <div>
          <h2 className="text-lg font-bold">{title}</h2>
          {subtitle && <p className="mt-1 text-sm text-globospot-muted">{subtitle}</p>}
        </div>

        {right}
      </div>

      {children}
    </section>
  );
}