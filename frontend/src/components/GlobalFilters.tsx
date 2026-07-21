// frontend/src/components/GlobalFilters.tsx

import type { PracaName, UnicasFilters } from "../types/globospot";

const PRACAS: PracaName[] = [
  "Eptv Campinas",
  "Eptv Central",
  "Eptv Ribeirao",
  "Eptv Sul De Minas"
];

const DOW_OPTIONS = [
  { label: "Seg", value: 0 },
  { label: "Ter", value: 1 },
  { label: "Qua", value: 2 },
  { label: "Qui", value: 3 },
  { label: "Sex", value: 4 },
  { label: "Sáb", value: 5 },
  { label: "Dom", value: 6 }
];

function minToInput(minute: number): string {
  const hh = Math.floor(minute / 60);
  const mm = minute % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}

function inputToMin(value: string): number {
  const [hh, mm] = value.split(":").map(Number);
  return hh * 60 + mm;
}

interface Props {
  praca: PracaName;
  filters: UnicasFilters;
  onPracaChange: (value: PracaName) => void;
  onFiltersChange: (value: UnicasFilters) => void;
  onApply?: () => void;

  /**
   * Mantém compatibilidade com as demais páginas.
   * A aba Diário define false porque suas janelas são automáticas.
   */
  showTimeRange?: boolean;

  title?: string;
  subtitle?: string;
}

export default function GlobalFilters({
  praca,
  filters,
  onPracaChange,
  onFiltersChange,
  onApply,
  showTimeRange = true,
  title = "Filtros globais",
  subtitle = "Os filtros alimentam TVs Únicas, Programas e Diário."
}: Props) {
  function update<K extends keyof UnicasFilters>(
    key: K,
    value: UnicasFilters[K]
  ) {
    onFiltersChange({
      ...filters,
      [key]: value
    });
  }

  function toggleDow(value: number) {
    const has = filters.dow_idx.includes(value);

    const next = has
      ? filters.dow_idx.filter((day) => day !== value)
      : [...filters.dow_idx, value].sort((a, b) => a - b);

    update("dow_idx", next);
  }

  return (
    <section className="glass-panel min-w-0 max-w-full rounded-3xl p-5">
      <div className="mb-4 flex flex-col justify-between gap-3 md:flex-row md:items-center">
        <div>
          <h2 className="text-lg font-bold">{title}</h2>
          <p className="text-sm text-globospot-muted">{subtitle}</p>
        </div>

        {onApply && (
          <button
            type="button"
            onClick={onApply}
            className="rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-2.5 text-sm font-bold text-white shadow-card transition hover:brightness-110"
          >
            Aplicar filtros
          </button>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <label className="min-w-0 space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Praça
          </span>

          <select
            className="input-base min-w-0"
            value={praca}
            onChange={(event) =>
              onPracaChange(event.target.value as PracaName)
            }
          >
            {PRACAS.map((item) => (
              <option key={item} value={item}>
                {item.replace("Eptv ", "")}
              </option>
            ))}
          </select>
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Ref. início
          </span>

          <input
            className="input-base min-w-0"
            type="date"
            value={filters.ref_start}
            onChange={(event) => update("ref_start", event.target.value)}
          />
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Ref. fim
          </span>

          <input
            className="input-base min-w-0"
            type="date"
            value={filters.ref_end}
            onChange={(event) => update("ref_end", event.target.value)}
          />
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Comp. início
          </span>

          <input
            className="input-base min-w-0"
            type="date"
            value={filters.comp_start}
            onChange={(event) => update("comp_start", event.target.value)}
          />
        </label>

        <label className="min-w-0 space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Comp. fim
          </span>

          <input
            className="input-base min-w-0"
            type="date"
            value={filters.comp_end}
            onChange={(event) => update("comp_end", event.target.value)}
          />
        </label>
      </div>

      <div
        className={[
          "mt-4 grid gap-4",
          showTimeRange
            ? "md:grid-cols-[1fr_1fr_2fr]"
            : "md:grid-cols-1"
        ].join(" ")}
      >
        {showTimeRange && (
          <>
            <label className="min-w-0 space-y-1.5">
              <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
                Hora início
              </span>

              <input
                className="input-base min-w-0"
                type="time"
                value={minToInput(filters.min_start)}
                onChange={(event) =>
                  update("min_start", inputToMin(event.target.value))
                }
              />
            </label>

            <label className="min-w-0 space-y-1.5">
              <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
                Hora fim
              </span>

              <input
                className="input-base min-w-0"
                type="time"
                value={minToInput(filters.min_end)}
                onChange={(event) =>
                  update("min_end", inputToMin(event.target.value))
                }
              />
            </label>
          </>
        )}

        <div className="space-y-1.5">
          <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
            Dias da semana
          </span>

          <div className="flex flex-wrap gap-2">
            {DOW_OPTIONS.map((item) => {
              const active = filters.dow_idx.includes(item.value);

              return (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => toggleDow(item.value)}
                  className={[
                    "rounded-xl px-3 py-2 text-sm font-semibold transition",
                    active
                      ? "bg-globospot-blue text-white"
                      : "bg-white/5 text-globospot-muted hover:bg-white/10 hover:text-white"
                  ].join(" ")}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
