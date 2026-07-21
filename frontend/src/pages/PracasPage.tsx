// frontend/src/pages/PracasPage.tsx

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
  getTotaisMensal,
  getTotaisSemanal,
  getUnicasComparison
} from "../services/api";
import type {
  PracaName,
  TotaisMensalResponse,
  TotaisSemanalResponse,
  UnicasComparisonResponse,
  UnicasFilters,
  WeeklySeriesPoint
} from "../types/globospot";
import { formatNumber } from "../utils/format";

const BLUE_REF = "#0010FF";
const ORANGE_PREV = "#FF7A00";
const GREEN_PEAK = "#16A34A";
const RED_VALLEY = "#DC2626";

const AXIS_TEXT = "#374151";
const GRID_LINE = "#e5e7eb";
const AXIS_LINE = "#9ca3af";

type MarkPointItem = {
  name: string;
  coord: [string, number];
  value: number;
  label?: Record<string, unknown>;
  itemStyle?: Record<string, unknown>;
};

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

function monthlyLabel(color: string, position: "top" | "bottom" = "top") {
  return {
    show: true,
    position,
    distance: 8,
    color,
    fontSize: 10,
    fontWeight: 700,
    formatter: (params: { value: number | null }) => {
      if (params.value === null || params.value === undefined) return "";
      return formatNumber(params.value);
    }
  };
}

function weeklyMarkPointLabel(color: string, position: "top" | "bottom" = "top") {
  return {
    show: true,
    position,
    distance: 10,
    color,
    fontSize: 11,
    fontWeight: 800,
    backgroundColor: "rgba(255, 255, 255, 0.94)",
    borderColor: `${color}33`,
    borderWidth: 1,
    padding: [3, 5],
    borderRadius: 5,
    formatter: (params: { value: number | null }) => {
      if (params.value === null || params.value === undefined) return "";
      return formatNumber(params.value);
    }
  };
}

function getWeeklyHighlightIndexes(series: WeeklySeriesPoint[]): Set<number> {
  const valid = series
    .map((item, index) => ({
      index,
      week: item.week,
      value: item.current_value
    }))
    .filter((item): item is { index: number; week: number; value: number } => {
      return item.value !== null && item.value !== undefined && !Number.isNaN(item.value);
    });

  const indexes = new Set<number>();

  if (valid.length === 0) return indexes;

  const last = valid[valid.length - 1];
  indexes.add(last.index);

  let peak = valid[0];
  let valley = valid[0];

  for (const item of valid) {
    if (item.value > peak.value) peak = item;
    if (item.value < valley.value) valley = item;
  }

  indexes.add(peak.index);
  indexes.add(valley.index);

  return indexes;
}

function getWeeklyMarkPoints(series: WeeklySeriesPoint[]): MarkPointItem[] {
  const valid = series
    .map((item, index) => ({
      index,
      week: item.week,
      value: item.current_value
    }))
    .filter((item): item is { index: number; week: number; value: number } => {
      return item.value !== null && item.value !== undefined && !Number.isNaN(item.value);
    });

  if (valid.length === 0) return [];

  const highlightIndexes = getWeeklyHighlightIndexes(series);

  let peakIndex: number | null = null;
  let valleyIndex: number | null = null;

  let peakValue = -Infinity;
  let valleyValue = Infinity;

  for (const item of valid) {
    if (item.value > peakValue) {
      peakValue = item.value;
      peakIndex = item.index;
    }

    if (item.value < valleyValue) {
      valleyValue = item.value;
      valleyIndex = item.index;
    }
  }

  const markPoints: MarkPointItem[] = [];

  for (const index of highlightIndexes) {
    const item = series[index];

    if (!item || item.current_value === null || item.current_value === undefined) {
      continue;
    }

    const isPeak = index === peakIndex;
    const isValley = index === valleyIndex;

    const color = isPeak ? GREEN_PEAK : isValley ? RED_VALLEY : BLUE_REF;

    markPoints.push({
      name: isPeak ? "Pico" : isValley ? "Vale" : "Última semana",
      coord: [`S${item.week}`, item.current_value],
      value: item.current_value,
      label: weeklyMarkPointLabel(color, isValley ? "bottom" : "top"),
      itemStyle: {
        color,
        borderColor: "#ffffff",
        borderWidth: 2
      }
    });
  }

  return markPoints;
}

export default function PracasPage() {
  const [praca, setPraca] = useState<PracaName>(DEFAULT_PRACA);
  const [filters, setFilters] = useState<UnicasFilters>(DEFAULT_FILTERS);

  const [unicas, setUnicas] = useState<UnicasComparisonResponse | null>(null);
  const [mensal, setMensal] = useState<TotaisMensalResponse | null>(null);
  const [semanal, setSemanal] = useState<TotaisSemanalResponse | null>(null);

  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function load() {
    try {
      setLoading(true);
      setErro(null);

      const [u, m, s] = await Promise.all([
        getUnicasComparison(praca, filters),
        getTotaisMensal(praca, 2026, 2025),
        getTotaisSemanal(praca, 2026, 15, "mesma_semana_ano_anterior")
      ]);

      setUnicas(u);
      setMensal(m);
      setSemanal(s);
    } catch (error) {
      setErro(error instanceof Error ? error.message : "Erro ao carregar dados da praça.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [praca]);

  const unicasOption = useMemo(() => {
    const curve = unicas?.curve ?? [];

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
  }, [unicas]);

  const mensalOption = useMemo(() => {
    const series = mensal?.series ?? [];
    const anoAtual = String(mensal?.year_cur ?? "Ano atual");
    const anoAnterior = String(mensal?.year_prev ?? "Ano anterior");

    return {
      backgroundColor: "#ffffff",
      color: [BLUE_REF, ORANGE_PREV],
      tooltip: baseTooltip(),
      legend: baseLegend(),
      grid: {
        ...baseGrid(),
        top: 62
      },
      xAxis: baseCategoryAxis(series.map((p) => p.month_label)),
      yAxis: baseValueAxis(),
      series: [
        {
          name: anoAtual,
          type: "line",
          smooth: true,
          showSymbol: true,
          symbol: "circle",
          symbolSize: 7,
          connectNulls: false,
          data: series.map((p) => p.current_value),
          label: monthlyLabel(BLUE_REF, "top"),
          lineStyle: {
            width: 3,
            color: BLUE_REF,
            type: "solid"
          },
          itemStyle: {
            color: BLUE_REF
          },
          emphasis: {
            focus: "series"
          }
        },
        {
          name: anoAnterior,
          type: "line",
          smooth: true,
          showSymbol: true,
          symbol: "circle",
          symbolSize: 7,
          connectNulls: true,
          data: series.map((p) => p.previous_value),
          label: monthlyLabel(ORANGE_PREV, "bottom"),
          lineStyle: {
            width: 3,
            color: ORANGE_PREV,
            type: "solid"
          },
          itemStyle: {
            color: ORANGE_PREV
          },
          emphasis: {
            focus: "series"
          }
        }
      ]
    };
  }, [mensal]);

  const semanalOption = useMemo(() => {
    const series = semanal?.series ?? [];
    const anoAtual = String(semanal?.year_cur ?? "Ano atual");
    const anoAnterior = String(semanal?.year_prev ?? "Ano anterior");
    const markPoints = getWeeklyMarkPoints(series);

    return {
      backgroundColor: "#ffffff",
      color: [BLUE_REF, ORANGE_PREV],
      tooltip: baseTooltip(),
      legend: baseLegend(),
      grid: {
        ...baseGrid(),
        top: 64
      },
      xAxis: baseCategoryAxis(
        series.map((p) => `S${p.week}`),
        3
      ),
      yAxis: baseValueAxis(),
      series: [
        {
          name: anoAtual,
          type: "line",
          smooth: true,
          showSymbol: false,
          connectNulls: false,
          data: series.map((p) => p.current_value),
          lineStyle: {
            width: 3,
            color: BLUE_REF,
            type: "solid"
          },
          itemStyle: {
            color: BLUE_REF
          },
          markPoint: {
            symbol: "circle",
            symbolSize: 10,
            data: markPoints,
            emphasis: {
              disabled: true
            }
          },
          emphasis: {
            focus: "series"
          }
        },
        {
          name: anoAnterior,
          type: "line",
          smooth: true,
          showSymbol: false,
          connectNulls: true,
          data: series.map((p) => p.previous_value),
          lineStyle: {
            width: 3,
            color: ORANGE_PREV,
            type: "solid"
          },
          itemStyle: {
            color: ORANGE_PREV
          },
          emphasis: {
            focus: "series"
          }
        }
      ]
    };
  }, [semanal]);

  return (
    <div className="space-y-6">
      <GlobalFilters
        praca={praca}
        filters={filters}
        onPracaChange={setPraca}
        onFiltersChange={setFilters}
        onApply={load}
      />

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
              title="TVs Únicas — Referência"
              value={unicas?.kpi.ref_value}
              subtitle="Média no período filtrado"
              deltaPct={unicas?.kpi.delta_pct}
              deltaAbs={unicas?.kpi.delta_abs}
            />

            <KpiCard
              title="TVs Totais — Mensal"
              value={mensal?.kpi.ref_value}
              subtitle={`${mensal?.year_cur ?? "Ano atual"} vs ${mensal?.year_prev ?? "ano anterior"}`}
              deltaPct={mensal?.kpi.delta_pct}
              deltaAbs={mensal?.kpi.delta_abs}
            />

            <KpiCard
              title="TVs Totais — Semana 15"
              value={semanal?.kpi.ref_value}
              subtitle="Mesmo período do ano anterior"
              deltaPct={semanal?.kpi.delta_pct}
              deltaAbs={semanal?.kpi.delta_abs}
            />
          </section>

          <ChartCard
            title="TVs Únicas minuto a minuto"
            subtitle="Referência em azul sólido x comparativo em azul pontilhado"
          >
            {whiteChartWrapper(<ReactECharts option={unicasOption} style={{ height: 420 }} />)}
          </ChartCard>

          <div className="grid gap-6 xl:grid-cols-2">
            <ChartCard
              title="TVs Totais — mensal"
              subtitle="Ano atual em azul x ano anterior em laranja, com rótulos em todos os meses"
            >
              {whiteChartWrapper(<ReactECharts option={mensalOption} style={{ height: 380 }} />)}
            </ChartCard>

            <ChartCard
              title="TVs Totais — semanal"
              subtitle="Pico em verde, vale em vermelho e última semana em azul"
            >
              {whiteChartWrapper(<ReactECharts option={semanalOption} style={{ height: 380 }} />)}
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
}