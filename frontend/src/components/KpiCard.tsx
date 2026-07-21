// frontend/src/components/KpiCard.tsx

import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";

import { deltaClass, formatNumber, formatPct } from "../utils/format";

interface Props {
  title: string;
  value: number | null | undefined;
  subtitle?: string;
  deltaPct?: number | null;
  deltaAbs?: number | null;
  valueDigits?: number;
}

export default function KpiCard({
  title,
  value,
  subtitle,
  deltaPct,
  deltaAbs,
  valueDigits = 0
}: Props) {
  const isPositive = deltaPct !== null && deltaPct !== undefined && deltaPct > 0;
  const isNegative = deltaPct !== null && deltaPct !== undefined && deltaPct < 0;

  const Icon = isPositive ? ArrowUpRight : isNegative ? ArrowDownRight : ArrowRight;

  return (
    <div className="glass-panel rounded-3xl p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-sm font-semibold text-globospot-muted">{title}</div>
          <div className="mt-2 text-3xl font-black tracking-tight">
            {formatNumber(value, valueDigits)}
          </div>

          {subtitle && <div className="mt-1 text-sm text-globospot-muted">{subtitle}</div>}
        </div>

        <div
          className={[
            "flex h-11 w-11 items-center justify-center rounded-2xl",
            isPositive
              ? "bg-globospot-green/15 text-globospot-green"
              : isNegative
                ? "bg-globospot-red/15 text-globospot-red"
                : "bg-white/10 text-globospot-muted"
          ].join(" ")}
        >
          <Icon className="h-5 w-5" />
        </div>
      </div>

      <div className="mt-5 flex items-center justify-between rounded-2xl bg-white/[0.035] px-3 py-2">
        <span className="text-xs text-globospot-muted">Variação</span>
        <span className={`text-sm font-bold ${deltaClass(deltaPct)}`}>
          {formatPct(deltaPct)}
          {deltaAbs !== null && deltaAbs !== undefined ? (
            <span className="ml-2 text-xs opacity-80">({formatNumber(deltaAbs)})</span>
          ) : null}
        </span>
      </div>
    </div>
  );
}