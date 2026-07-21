// frontend/src/pages/ProgramasPage.tsx

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import ReactECharts from "echarts-for-react";

import ChartCard from "../components/ChartCard";
import GlobalFilters from "../components/GlobalFilters";
import KpiCard from "../components/KpiCard";
import LoadingState from "../components/LoadingState";
import {
  DEFAULT_FILTERS,
  DEFAULT_PRACA,
  getProgramasAnalise,
  getProgramasDisponiveis
} from "../services/api";
import type {
  PracaName,
  ProgramCard,
  ProgramasAnalysisResponse,
  ProgramWindow,
  UnicasFilters
} from "../types/globospot";
import { deltaClass, formatNumber, formatPct } from "../utils/format";

const DEFAULT_PROGRAMAS = ["Bom Dia Cidade", "EPTV1", "Globo Esporte", "EPTV2"];

const BLUE_REF = "#0010FF";
const AXIS_TEXT = "#374151";
const GRID_LINE = "#e5e7eb";
const AXIS_LINE = "#9ca3af";

const FALLBACK_PROGRAM_COLORS = [
  "#1D4ED8",
  "#7C3AED",
  "#059669",
  "#EA580C",
  "#DB2777",
  "#0891B2",
  "#CA8A04",
  "#DC2626"
];

function baseTooltip() {
  return {
    trigger: "axis",
    backgroundColor: "#ffffff",
    borderColor: "#d1d5db",
    borderWidth: 1,
    textStyle: {
      color: "#111827"
    }
  };
}

function baseLegend() {
  return {
    top: 0,
    textStyle: {
      color: "#111827",
      fontWeight: 600
    }
  };
}

function baseGrid() {
  return {
    left: 60,
    right: 34,
    top: 56,
    bottom: 44,
    containLabel: true
  };
}

function baseCategoryAxis(data: string[], interval: number | "auto" = "auto") {
  return {
    type: "category",
    data,
    axisLabel: {
      color: AXIS_TEXT,
      interval
    },
    axisLine: {
      lineStyle: {
        color: AXIS_LINE
      }
    },
    axisTick: {
      lineStyle: {
        color: AXIS_LINE
      }
    }
  };
}

function baseValueAxis() {
  return {
    type: "value",
    axisLabel: {
      color: AXIS_TEXT,
      formatter: (value: number) => formatNumber(value)
    },
    axisLine: {
      lineStyle: {
        color: AXIS_LINE
      }
    },
    splitLine: {
      lineStyle: {
        color: GRID_LINE
      }
    }
  };
}

function whiteChartWrapper(children: ReactNode) {
  return <div className="overflow-hidden rounded-2xl bg-white p-3">{children}</div>;
}

function normalizeHexColor(color?: string | null, fallback = BLUE_REF): string {
  if (!color) return fallback;

  const value = color.trim();

  if (/^#[0-9A-Fa-f]{6}$/.test(value)) {
    return value;
  }

  if (/^#[0-9A-Fa-f]{3}$/.test(value)) {
    const r = value[1];
    const g = value[2];
    const b = value[3];
    return `#${r}${r}${g}${g}${b}${b}`;
  }

  return fallback;
}

function hexToRgb(color?: string | null, fallback = BLUE_REF) {
  const hex = normalizeHexColor(color, fallback).replace("#", "");

  return {
    r: parseInt(hex.slice(0, 2), 16),
    g: parseInt(hex.slice(2, 4), 16),
    b: parseInt(hex.slice(4, 6), 16)
  };
}

function hexToRgba(color?: string | null, alpha = 0.14, fallback = BLUE_REF): string {
  const { r, g, b } = hexToRgb(color, fallback);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function getProgramFallbackColor(programa: string): string {
  let hash = 0;

  for (let i = 0; i < programa.length; i += 1) {
    hash = programa.charCodeAt(i) + ((hash << 5) - hash);
  }

  const idx = Math.abs(hash) % FALLBACK_PROGRAM_COLORS.length;
  return FALLBACK_PROGRAM_COLORS[idx];
}

function getProgramColor(win: ProgramWindow): string {
  return normalizeHexColor(win.color, getProgramFallbackColor(win.programa));
}

function dedupeWindows(windows: ProgramWindow[]): ProgramWindow[] {
  const seen = new Set<string>();
  const out: ProgramWindow[] = [];

  for (const win of windows) {
    const key = `${win.programa}-${win.start_min}-${win.end_min}`;

    if (seen.has(key)) continue;

    seen.add(key);
    out.push(win);
  }

  return out.sort((a, b) => {
    if (a.start_min !== b.start_min) return a.start_min - b.start_min;
    return a.end_min - b.end_min;
  });
}

export default function ProgramasPage() {
  const [praca, setPraca] = useState<PracaName>(DEFAULT_PRACA);
  const [filters, setFilters] = useState<UnicasFilters>(DEFAULT_FILTERS);
  const [programasDisponiveis, setProgramasDisponiveis] = useState<string[]>([]);
  const [programasSelecionados, setProgramasSelecionados] = useState<string[]>(DEFAULT_PROGRAMAS);
  const [data, setData] = useState<ProgramasAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function loadDisponiveis() {
    const response = await getProgramasDisponiveis(praca, filters);
    setProgramasDisponiveis(response.programas);
    return response.programas;
  }

  async function loadAnalise() {
    try {
      setLoading(true);
      setErro(null);

      await loadDisponiveis();

      const response = await getProgramasAnalise(praca, filters, programasSelecionados);
      setData(response);
    } catch (error) {
      setErro(error instanceof Error ? error.message : "Erro ao carregar análise de programas.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAnalise();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [praca]);

  function togglePrograma(programa: string) {
    setProgramasSelecionados((current) => {
      if (current.includes(programa)) {
        return current.filter((p) => p !== programa);
      }

      return [...current, programa];
    });
  }

  const selectedWindows = useMemo(() => {
    return dedupeWindows(data?.selected_windows ?? []);
  }, [data]);

  const chartOption = useMemo(() => {
    const curve = data?.curve ?? [];

    const markAreas = selectedWindows.map((win) => {
      const programColor = getProgramColor(win);

      return [
        {
          name: win.programa,
          xAxis: win.start_label,
          itemStyle: {
            color: hexToRgba(programColor, 0.12),
            borderColor: hexToRgba(programColor, 0.42),
            borderWidth: 1
          },
          label: {
            show: false
          }
        },
        {
          xAxis: win.end_label
        }
      ];
    });

    return {
      backgroundColor: "#ffffff",
      color: [BLUE_REF, BLUE_REF],
      tooltip: baseTooltip(),
      legend: baseLegend(),
      grid: baseGrid(),
      xAxis: baseCategoryAxis(
        curve.map((p) => p.label),
        89
      ),
      yAxis: baseValueAxis(),
      series: [
        {
          name: "Referência",
          type: "line",
          smooth: true,
          showSymbol: false,
          connectNulls: true,
          data: curve.map((p) => p.ref_value),
          lineStyle: {
            width: 3,
            color: BLUE_REF,
            type: "solid"
          },
          itemStyle: {
            color: BLUE_REF
          },
          markArea: {
            silent: true,
            data: markAreas
          },
          emphasis: {
            focus: "series"
          }
        },
        {
          name: "Comparativo",
          type: "line",
          smooth: true,
          showSymbol: false,
          connectNulls: true,
          data: curve.map((p) => p.comp_value),
          lineStyle: {
            width: 3,
            color: BLUE_REF,
            type: [1, 8],
            cap: "round"
          },
          itemStyle: {
            color: BLUE_REF
          },
          emphasis: {
            focus: "series"
          }
        }
      ]
    };
  }, [data, selectedWindows]);

  return (
    <div className="space-y-6">
      <GlobalFilters
        praca={praca}
        filters={filters}
        onPracaChange={setPraca}
        onFiltersChange={setFilters}
        onApply={loadAnalise}
      />

      <ChartCard
        title="Seleção de programas"
        subtitle="Escolha os programas para destacar na curva e gerar cards."
        right={
          <button
            type="button"
            onClick={loadAnalise}
            className="rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-2.5 text-sm font-bold text-white shadow-card"
          >
            Atualizar análise
          </button>
        }
      >
        <div className="flex flex-wrap gap-2">
          {programasDisponiveis.map((programa) => {
            const active = programasSelecionados.includes(programa);

            return (
              <button
                key={programa}
                type="button"
                onClick={() => togglePrograma(programa)}
                className={[
                  "rounded-xl px-3 py-2 text-sm font-semibold transition",
                  active
                    ? "bg-globospot-blue text-white"
                    : "bg-white/5 text-globospot-muted hover:bg-white/10 hover:text-white"
                ].join(" ")}
              >
                {programa}
              </button>
            );
          })}
        </div>
      </ChartCard>

      {erro && (
        <div className="rounded-3xl border border-globospot-red/25 bg-globospot-red/10 p-4 text-globospot-red">
          {erro}
        </div>
      )}

      {loading ? (
        <LoadingState />
      ) : (
        <>
          <section className="grid gap-4 md:grid-cols-3">
            <KpiCard
              title="Praça — média referência"
              value={data?.kpi_praca.ref_value}
              subtitle={praca.replace("Eptv ", "")}
              deltaPct={data?.kpi_praca.delta_pct}
              deltaAbs={data?.kpi_praca.delta_abs}
            />

            <KpiCard
              title="Programas selecionados"
              value={data?.cards.length ?? 0}
              subtitle="Cards calculados"
              valueDigits={0}
            />

            <KpiCard
              title="Pontos da curva"
              value={data?.curve.length ?? 0}
              subtitle="Minutos no período filtrado"
              valueDigits={0}
            />
          </section>

          <ChartCard
            title="Curva de audiência por horário"
            subtitle="Referência em azul sólido x comparativo em azul pontilhado, com faixas nas cores do padrão antigo"
          >
            {whiteChartWrapper(
              <>
                <ReactECharts option={chartOption} style={{ height: 460 }} />

                {selectedWindows.length > 0 && (
                  <ProgramWindowsLegend windows={selectedWindows} />
                )}
              </>
            )}
          </ChartCard>

          <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {(data?.cards ?? []).map((card) => (
              <ProgramMiniCard
                key={`${card.programa}-${card.start_min}-${card.end_min}`}
                card={card}
                windowColor={
                  selectedWindows.find((win) => win.programa === card.programa)?.color
                }
              />
            ))}
          </section>
        </>
      )}
    </div>
  );
}

function ProgramWindowsLegend({ windows }: { windows: ProgramWindow[] }) {
  return (
    <div className="mt-3 rounded-2xl border border-white/10 bg-globospot-panel p-3 shadow-card">
      <div className="mb-2 text-xs font-bold uppercase tracking-wide text-globospot-muted">
        Programas destacados
      </div>

      <div className="flex flex-wrap gap-2">
        {windows.map((win) => {
          const color = getProgramColor(win);

          return (
            <div
              key={`${win.programa}-${win.start_min}-${win.end_min}`}
              className="flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-bold text-white"
              style={{
                borderColor: hexToRgba(color, 0.48),
                backgroundColor: hexToRgba(color, 0.16)
              }}
            >
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{
                  backgroundColor: color,
                  boxShadow: `0 0 0 3px ${hexToRgba(color, 0.18)}`
                }}
              />
              <span style={{ color }}>{win.programa}</span>
              <span className="font-semibold text-white/70">
                {win.start_label}–{win.end_label}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ProgramMiniCard({
  card,
  windowColor
}: {
  card: ProgramCard;
  windowColor?: string | null;
}) {
  const programColor = normalizeHexColor(windowColor, getProgramFallbackColor(card.programa));

  return (
    <div
      className="glass-panel rounded-3xl p-5"
      style={{
        borderColor: hexToRgba(programColor, 0.32)
      }}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-globospot-muted">{card.label}</div>
          <h3 className="mt-1 text-xl font-black" style={{ color: programColor }}>
            {card.programa}
          </h3>
        </div>

        <span
          className="mt-1 h-3 w-3 shrink-0 rounded-full"
          style={{ backgroundColor: programColor }}
        />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3">
        <div className="rounded-2xl bg-white/[0.035] p-3">
          <div className="text-xs text-globospot-muted">Referência</div>
          <div className="mt-1 text-lg font-bold">{formatNumber(card.ref_value)}</div>
        </div>

        <div className="rounded-2xl bg-white/[0.035] p-3">
          <div className="text-xs text-globospot-muted">Comparativo</div>
          <div className="mt-1 text-lg font-bold">{formatNumber(card.comp_value)}</div>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-3">
        <span className="text-xs text-globospot-muted">Variação</span>
        <span className={`text-sm font-black ${deltaClass(card.delta_pct)}`}>
          {formatPct(card.delta_pct)}
        </span>
      </div>
    </div>
  );
}