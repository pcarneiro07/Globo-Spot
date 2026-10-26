import { useEffect, useMemo, useRef, useState } from "react";
import ReactECharts from "echarts-for-react";
import { CalendarRange, Clock3 } from "lucide-react";

import ChartCard from "../components/ChartCard";
import GlobalFilters from "../components/GlobalFilters";
import LoadingState from "../components/LoadingState";
import {
  DEFAULT_FILTERS,
  DEFAULT_PRACA,
  getFaixasHorariasEvolucao
} from "../services/api";
import type {
  FaixasHorariasAggregation,
  FaixasHorariasPoint,
  FaixasHorariasResponse,
  PracaName,
  UnicasFilters
} from "../types/globospot";
import { formatNumber, minuteToHHMM } from "../utils/format";

const BLUE_REF = "#0010FF";
const ORANGE_COMP = "#FF7A00";
const AXIS_TEXT = "#374151";
const AXIS_LINE = "#9CA3AF";
const GRID_LINE = "#E5E7EB";

function shouldShowPointLabel(
  index: number,
  total: number,
  aggregation: FaixasHorariasAggregation
): boolean {
  if (aggregation === "diario") return false;
  if (aggregation === "semanal") return true;
  if (aggregation !== "mensal") return false;

  if (total <= 8) return true;

  if (total <= 16) {
    return index % 2 === 0 || index === total - 1;
  }

  const step = Math.ceil(total / 8);
  return index === 0 || index === total - 1 || index % step === 0;
}

function formatChartLabel(value: unknown): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "";

  return value.toLocaleString("pt-BR", {
    maximumFractionDigits: 0
  });
}

function aggregatedAxisLabel(
  aggregation: FaixasHorariasAggregation,
  index: number,
  fallback: string
): string {
  if (aggregation === "semanal") return `Sem. ${index + 1}`;
  if (aggregation === "mensal") return `Mês ${index + 1}`;
  return fallback;
}

const AGGREGATIONS: Array<{
  value: FaixasHorariasAggregation;
  label: string;
}> = [
  { value: "diario", label: "Diário" },
  { value: "semanal", label: "Semanal" },
  { value: "mensal", label: "Mensal" }
];

function formatDateRange(start: string, end: string): string {
  const formatter = new Intl.DateTimeFormat("pt-BR");
  const parse = (value: string) => new Date(`${value}T12:00:00`);

  return `${formatter.format(parse(start))} a ${formatter.format(parse(end))}`;
}

function pointPeriodLabel(
  point: FaixasHorariasPoint,
  side: "ref" | "comp"
): string {
  const label = side === "ref" ? point.ref_label : point.comp_label;
  return label || "Sem período correspondente";
}

function tooltipValue(value?: number | null): string {
  return value === null || value === undefined
    ? "Sem dado"
    : formatNumber(value, 0);
}

function createTooltip(series: FaixasHorariasPoint[]) {
  return (params: Array<{ dataIndex: number }>) => {
    const index = params[0]?.dataIndex ?? 0;
    const point = series[index];

    if (!point) return "";

    return [
      `<strong>${point.label}</strong>`,
      `<span style="color:${BLUE_REF}">●</span> Referência: ${pointPeriodLabel(point, "ref")}`,
      `<strong style="margin-left:14px">${tooltipValue(point.ref_value)}</strong>`,
      `<span style="color:${ORANGE_COMP}">●</span> Comparativo: ${pointPeriodLabel(point, "comp")}`,
      `<strong style="margin-left:14px">${tooltipValue(point.comp_value)}</strong>`
    ].join("<br/>");
  };
}

export default function FaixasHorariasPage() {
  const [praca, setPraca] = useState<PracaName>(DEFAULT_PRACA);
  const [filters, setFilters] = useState<UnicasFilters>(DEFAULT_FILTERS);
  const [aggregation, setAggregation] =
    useState<FaixasHorariasAggregation>("diario");
  const [data, setData] = useState<FaixasHorariasResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latestRequestId = useRef(0);

  async function load(nextAggregation = aggregation) {
    const requestId = ++latestRequestId.current;
    const requestPraca = praca;
    const requestFilters = {
      ...filters,
      dow_idx: [...filters.dow_idx]
    };

    if (requestFilters.dow_idx.length === 0) {
      setData(null);
      setError("Selecione pelo menos um dia da semana.");
      setLoading(false);
      return;
    }

    try {
      setLoading(true);
      setError(null);

      const response = await getFaixasHorariasEvolucao(
        requestPraca,
        requestFilters,
        nextAggregation
      );

      if (requestId !== latestRequestId.current) return;

      setData(response);

      if (!response.success && response.series.length === 0) {
        setError(response.message || "Sem dados para os filtros selecionados.");
      }
    } catch (caught) {
      if (requestId !== latestRequestId.current) return;

      setData(null);
      setError(
        caught instanceof Error
          ? caught.message
          : "Erro ao carregar Faixas Horárias."
      );
    } finally {
      if (requestId === latestRequestId.current) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [praca]);

  function selectAggregation(value: FaixasHorariasAggregation) {
    setAggregation(value);
    load(value);
  }

  const hasValues = useMemo(
    () =>
      (data?.series ?? []).some(
        (point) => point.ref_value != null || point.comp_value != null
      ),
    [data]
  );

  const chartOption = useMemo(() => {
    const series = data?.series ?? [];
    const showPointLabels =
      aggregation === "semanal" || aggregation === "mensal";

    return {
      backgroundColor: "#FFFFFF",
      animationDuration: 450,
      color: [BLUE_REF, ORANGE_COMP],
      tooltip: {
        trigger: "axis",
        backgroundColor: "#FFFFFF",
        borderColor: "#D1D5DB",
        borderWidth: 1,
        confine: true,
        textStyle: { color: "#111827" },
        formatter: createTooltip(series)
      },
      legend: {
        top: 0,
        data: ["Referência", "Comparativo"],
        textStyle: { color: "#111827", fontWeight: 600 }
      },
      grid: {
        left: 32,
        right: 28,
        top: 60,
        bottom: showPointLabels && series.length > 8 ? 58 : 42,
        containLabel: true
      },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: series.map((point, index) =>
          aggregatedAxisLabel(aggregation, index, point.label)
        ),
        axisLabel: {
          color: AXIS_TEXT,
          interval: "auto",
          rotate: series.length > 8 ? 30 : 0,
          hideOverlap: true
        },
        axisLine: { lineStyle: { color: AXIS_LINE } },
        axisTick: { lineStyle: { color: AXIS_LINE } }
      },
      yAxis: {
        type: "value",
        name: "TVs Únicas",
        min: 0,
        nameTextStyle: { color: AXIS_TEXT, padding: [0, 0, 6, 0] },
        axisLabel: {
          color: AXIS_TEXT,
          formatter: (value: number) => formatNumber(value)
        },
        axisLine: { lineStyle: { color: AXIS_LINE } },
        splitLine: { lineStyle: { color: GRID_LINE } }
      },
      series: [
        {
          name: "Referência",
          type: "line",
          smooth: true,
          showSymbol: true,
          symbol: "circle",
          symbolSize: 7,
          connectNulls: false,
          data: series.map((point) => point.ref_value),
          lineStyle: { width: 4, color: BLUE_REF, type: "solid" },
          itemStyle: { color: BLUE_REF },
          label: {
            show: showPointLabels,
            position: "top",
            distance: 7,
            color: BLUE_REF,
            fontSize: 10,
            fontWeight: 600,
            textBorderColor: "#FFFFFF",
            textBorderWidth: 3,
            formatter: (params: { dataIndex: number; value: unknown }) => {
              if (
                !shouldShowPointLabel(
                  params.dataIndex,
                  series.length,
                  aggregation
                )
              ) {
                return "";
              }

              return formatChartLabel(params.value);
            }
          },
          labelLayout:
            aggregation === "semanal" ? undefined : { hideOverlap: true },
          emphasis: { focus: "series" }
        },
        {
          name: "Comparativo",
          type: "line",
          smooth: true,
          showSymbol: true,
          symbol: "circle",
          symbolSize: 7,
          connectNulls: false,
          data: series.map((point) => point.comp_value),
          lineStyle: { width: 4, color: ORANGE_COMP, type: "dashed" },
          itemStyle: { color: ORANGE_COMP },
          label: { show: false },
          emphasis: { focus: "series" }
        }
      ]
    };
  }, [aggregation, data]);

  const displayedFilters = data?.filters ?? filters;
  const timeRange = `${minuteToHHMM(displayedFilters.min_start)}–${minuteToHHMM(
    displayedFilters.min_end
  )}`;

  return (
    <div className="w-full min-w-0 max-w-[calc(100vw-3rem)] space-y-6 overflow-hidden lg:max-w-none">
      <section className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-globospot-blue2">
            <Clock3 className="h-4 w-4" />
            TVs Únicas por período
          </div>
          <h1 className="mt-2 text-3xl font-black text-white">Faixas Horárias</h1>
          <p className="mt-2 max-w-3xl text-sm text-globospot-muted">
            Evolução da audiência em uma janela horária manual, comparando os
            períodos pela mesma posição na sequência.
          </p>
        </div>

        <div
          className="grid w-full max-w-md grid-cols-3 rounded-2xl border border-white/10 bg-white/[0.04] p-1 lg:w-auto"
          aria-label="Agregação do gráfico"
        >
          {AGGREGATIONS.map((item) => (
            <button
              key={item.value}
              type="button"
              onClick={() => selectAggregation(item.value)}
              disabled={loading}
              className={[
                "min-w-0 rounded-xl px-2 py-2 text-sm font-bold transition sm:px-4",
                aggregation === item.value
                  ? "bg-globospot-blue text-white shadow-card"
                  : "text-globospot-muted hover:bg-white/[0.06] hover:text-white",
                loading ? "cursor-wait" : ""
              ].join(" ")}
            >
              {item.label}
            </button>
          ))}
        </div>
      </section>

      <GlobalFilters
        praca={praca}
        filters={filters}
        onPracaChange={setPraca}
        onFiltersChange={setFilters}
        onApply={() => load()}
        title="Filtros de Faixas Horárias"
        subtitle="Defina os dois períodos, os dias considerados e a janela horária manual."
      />

      {error && (
        <div className="rounded-3xl border border-globospot-amber/25 bg-globospot-amber/10 p-4 text-sm font-semibold text-globospot-amber">
          {error}
        </div>
      )}

      {loading ? (
        <LoadingState label="Calculando médias diárias..." />
      ) : (
        <>
          <section className="grid gap-4 md:grid-cols-2">
            <MetricCard
              title="Média Referência"
              value={data?.kpi.ref_mean}
              days={data?.kpi.ref_days ?? 0}
              period={formatDateRange(
                displayedFilters.ref_start,
                displayedFilters.ref_end
              )}
              timeRange={timeRange}
              color={BLUE_REF}
            />
            <MetricCard
              title="Média Comparativo"
              value={data?.kpi.comp_mean}
              days={data?.kpi.comp_days ?? 0}
              period={formatDateRange(
                displayedFilters.comp_start,
                displayedFilters.comp_end
              )}
              timeRange={timeRange}
              color={ORANGE_COMP}
            />
          </section>

          <ChartCard
            title={`Evolução ${AGGREGATIONS.find((item) => item.value === aggregation)?.label.toLowerCase()}`}
            subtitle="Referência em azul sólido e comparativo em laranja pontilhado"
            right={
              <span className="rounded-xl bg-white/5 px-3 py-2 text-xs font-bold text-globospot-muted">
                {timeRange}
              </span>
            }
          >
            {hasValues ? (
              <div className="w-full min-w-0 overflow-hidden rounded-2xl bg-white p-3">
                <ReactECharts
                  option={chartOption}
                  style={{ width: "100%", height: 440 }}
                  opts={{ renderer: "svg" }}
                  notMerge
                  lazyUpdate
                />
              </div>
            ) : (
              <div className="flex min-h-80 flex-col items-center justify-center rounded-2xl border border-dashed border-white/15 bg-white/[0.025] px-6 text-center">
                <CalendarRange className="h-8 w-8 text-globospot-muted" />
                <div className="mt-3 text-base font-bold text-white">
                  Nenhum dado encontrado
                </div>
                <p className="mt-1 max-w-md text-sm text-globospot-muted">
                  Ajuste os períodos, dias da semana ou a faixa horária e aplique
                  os filtros novamente.
                </p>
              </div>
            )}
          </ChartCard>
        </>
      )}
    </div>
  );
}

function MetricCard({
  title,
  value,
  days,
  period,
  timeRange,
  color
}: {
  title: string;
  value?: number | null;
  days: number;
  period: string;
  timeRange: string;
  color: string;
}) {
  return (
    <div className="glass-panel rounded-3xl p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-globospot-muted">{title}</div>
          <div className="mt-2 text-3xl font-black text-white">
            {formatNumber(value, 0)}
          </div>
        </div>
        <div
          className="mt-1 h-3 w-3 shrink-0 rounded-full"
          style={{ backgroundColor: color }}
        />
      </div>
      <div className="mt-5 grid gap-2 text-xs text-globospot-muted sm:grid-cols-[auto_1fr]">
        <span className="font-bold text-white">{days} dias considerados</span>
        <span className="sm:text-right">{period}</span>
        <span className="sm:col-span-2">Faixa {timeRange}</span>
      </div>
    </div>
  );
}
