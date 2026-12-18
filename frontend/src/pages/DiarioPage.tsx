// frontend/src/pages/DiarioPage.tsx

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode
} from "react";
import ReactECharts from "echarts-for-react";
import {
  CalendarRange,
  FileDown,
  LineChart,
  Loader2,
  Table2
} from "lucide-react";
import { toPng } from "html-to-image";

import ChartCard from "../components/ChartCard";
import GlobalFilters from "../components/GlobalFilters";
import LoadingState from "../components/LoadingState";
import {
  DEFAULT_FILTERS,
  DEFAULT_PRACA,
  getDiario
} from "../services/api";
import type {
  DiarioProgramChart,
  DiarioProgramRow,
  DiarioResponse,
  PracaName,
  UnicasFilters
} from "../types/globospot";
import {
  formatNumber,
  formatPct
} from "../utils/format";

const DIARIO_START_MIN = 4 * 60;
const DIARIO_END_MIN = 23 * 60 + 59;

const DIARIO_DEFAULT_FILTERS: UnicasFilters = {
  ...DEFAULT_FILTERS,
  min_start: DIARIO_START_MIN,
  min_end: DIARIO_END_MIN
};

const BLUE_REF = "#0010FF";
const BLUE_COMP = "#60A5FA";
const AXIS_TEXT = "#374151";
const GRID_LINE = "#E5E7EB";
const AXIS_LINE = "#9CA3AF";

const DOW_LABELS: Record<number, string> = {
  0: "Seg",
  1: "Ter",
  2: "Qua",
  3: "Qui",
  4: "Sex",
  5: "Sáb",
  6: "Dom"
};

function variationClass(value?: number | null) {
  if (
    value === null ||
    value === undefined ||
    Number.isNaN(value)
  ) {
    return "text-white";
  }

  if (value > 0) {
    return "text-emerald-400";
  }

  if (value < 0) {
    return "text-red-400";
  }

  return "text-white";
}

function variationBgClass(value?: number | null) {
  if (
    value === null ||
    value === undefined ||
    Number.isNaN(value)
  ) {
    return "bg-white/[0.04]";
  }

  if (value > 0) {
    return "bg-emerald-500/10";
  }

  if (value < 0) {
    return "bg-red-500/10";
  }

  return "bg-white/[0.04]";
}

function getDateLabel(value: string) {
  const date = new Date(`${value}T12:00:00`);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric"
  }).format(date);
}

function safeFilePart(value: string) {
  return value
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function formatPraca(praca: PracaName) {
  return praca.replace("Eptv ", "");
}

function rgbaFromHex(
  color?: string | null,
  alpha = 0.14
) {
  const fallback = "#2563EB";
  const raw = color?.trim() || fallback;

  const normalized =
    /^#[0-9A-Fa-f]{6}$/.test(raw)
      ? raw
      : fallback;

  const hex = normalized.slice(1);

  const red = Number.parseInt(
    hex.slice(0, 2),
    16
  );

  const green = Number.parseInt(
    hex.slice(2, 4),
    16
  );

  const blue = Number.parseInt(
    hex.slice(4, 6),
    16
  );

  return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
}

function buildDiarioFilters(
  filters: UnicasFilters
): UnicasFilters {
  return {
    ...filters,
    min_start: DIARIO_START_MIN,
    min_end: DIARIO_END_MIN
  };
}

function buildFilterSubtitle(
  praca: PracaName,
  filters: UnicasFilters
) {
  const dow =
    filters.dow_idx.length === 7
      ? "Todos os dias"
      : filters.dow_idx
          .map((day) => DOW_LABELS[day])
          .filter(Boolean)
          .join(", ");

  return [
    formatPraca(praca),
    `Ref. ${getDateLabel(filters.ref_start)} a ${getDateLabel(
      filters.ref_end
    )}`,
    `Comp. ${getDateLabel(filters.comp_start)} a ${getDateLabel(
      filters.comp_end
    )}`,
    dow || "Nenhum dia"
  ].join(" • ");
}

function wait(milliseconds: number) {
  return new Promise<void>((resolve) => {
    window.setTimeout(resolve, milliseconds);
  });
}

async function captureNode(
  node: HTMLElement,
  pixelRatio = 3
): Promise<string> {
  await document.fonts.ready;
  await wait(180);

  return toPng(node, {
    cacheBust: true,
    pixelRatio,
    backgroundColor: "#081426",
    width: node.scrollWidth,
    height: node.scrollHeight,
    style: {
      transform: "scale(1)",
      transformOrigin: "top left"
    }
  });
}

function getImageDimensions(
  dataUrl: string
): Promise<{
  width: number;
  height: number;
}> {
  return new Promise((resolve, reject) => {
    const image = new Image();

    image.onload = () => {
      resolve({
        width: image.naturalWidth,
        height: image.naturalHeight
      });
    };

    image.onerror = () => {
      reject(
        new Error(
          "Não foi possível medir a imagem gerada para o PowerPoint."
        )
      );
    };

    image.src = dataUrl;
  });
}

async function addCapturedSlide(
  pptx: any,
  title: string,
  subtitle: string,
  node: HTMLElement,
  pixelRatio = 3
) {
  const dataUrl = await captureNode(node, pixelRatio);
  const dimensions = await getImageDimensions(dataUrl);

  const slide = pptx.addSlide();

  slide.background = {
    color: "081426"
  };

  slide.addText(title, {
    x: 0.45,
    y: 0.22,
    w: 12.4,
    h: 0.42,
    fontFace: "Aptos Display",
    fontSize: 24,
    bold: true,
    color: "FFFFFF",
    margin: 0
  });

  slide.addText(subtitle, {
    x: 0.45,
    y: 0.72,
    w: 12.4,
    h: 0.28,
    fontFace: "Aptos",
    fontSize: 10,
    color: "9FB1C8",
    margin: 0
  });

  const maxX = 0.45;
  const maxY = 1.12;
  const maxWidth = 12.43;
  const maxHeight = 5.92;

  const imageRatio =
    dimensions.width / dimensions.height;

  const boxRatio =
    maxWidth / maxHeight;

  let imageWidth = maxWidth;
  let imageHeight = maxHeight;

  if (imageRatio > boxRatio) {
    imageHeight =
      maxWidth / imageRatio;
  } else {
    imageWidth =
      maxHeight * imageRatio;
  }

  const imageX =
    maxX +
    (maxWidth - imageWidth) / 2;

  const imageY =
    maxY +
    (maxHeight - imageHeight) / 2;

  slide.addImage({
    data: dataUrl,
    x: imageX,
    y: imageY,
    w: imageWidth,
    h: imageHeight
  });

  slide.addText("GloboSpot", {
    x: 11.65,
    y: 7.17,
    w: 1.2,
    h: 0.16,
    align: "right",
    fontFace: "Aptos",
    fontSize: 8,
    color: "5F7898",
    margin: 0
  });
}

function createProgramChartOption(
  chart: DiarioProgramChart
) {
  const labels = chart.curve.map(
    (point) => point.label
  );

  const programColor =
    chart.color || "#2563EB";

  const labelInterval = Math.max(
    0,
    Math.ceil(labels.length / 9) - 1
  );

  return {
    backgroundColor: "#FFFFFF",

    animation: false,

    tooltip: {
      trigger: "axis",
      backgroundColor: "#FFFFFF",
      borderColor: "#D1D5DB",
      borderWidth: 1,
      textStyle: {
        color: "#111827"
      },
      valueFormatter: (value: number | null) =>
        value === null ||
        value === undefined
          ? "—"
          : formatNumber(value)
    },

    legend: {
      top: 0,
      data: [
        "Referência",
        "Comparativo"
      ],
      textStyle: {
        color: "#111827",
        fontWeight: 700,
        fontSize: 13
      }
    },

    grid: {
      left: 12,
      right: 20,
      top: 36,
      bottom: 20,
      containLabel: true
    },

    xAxis: {
      type: "category",
      boundaryGap: false,
      data: labels,
      axisLabel: {
        color: AXIS_TEXT,
        interval: labelInterval,
        hideOverlap: true,
        fontSize: 12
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
    },

    yAxis: {
      type: "value",
      scale: true,
      axisLabel: {
        color: AXIS_TEXT,
        fontSize: 12,
        formatter: (value: number) =>
          formatNumber(value)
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
    },

    series: [
      {
        name: "Referência",
        type: "line",
        smooth: true,
        showSymbol: false,
        connectNulls: true,
        data: chart.curve.map(
          (point) => point.ref_value
        ),
        lineStyle: {
          width: 4,
          color: BLUE_REF,
          type: "solid"
        },
        itemStyle: {
          color: BLUE_REF
        },
        markArea: {
          silent: true,
          data: [
            [
              {
                name: chart.programa,
                xAxis:
                  chart.hora_inicio,
                itemStyle: {
                  color: rgbaFromHex(
                    programColor,
                    0.14
                  ),
                  borderColor:
                    rgbaFromHex(
                      programColor,
                      0.5
                    ),
                  borderWidth: 1
                },
                label: {
                  show: false
                }
              },
              {
                xAxis:
                  chart.hora_fim
              }
            ]
          ]
        }
      },
      {
        name: "Comparativo",
        type: "line",
        smooth: true,
        showSymbol: false,
        connectNulls: true,
        data: chart.curve.map(
          (point) =>
            point.comp_value
        ),
        lineStyle: {
          width: 4,
          color: BLUE_COMP,
          type: "dashed"
        },
        itemStyle: {
          color: BLUE_COMP
        }
      }
    ]
  };
}

export default function DiarioPage() {
  const [
    praca,
    setPraca
  ] = useState<PracaName>(
    DEFAULT_PRACA
  );

  const [
    filters,
    setFilters
  ] = useState<UnicasFilters>(
    DIARIO_DEFAULT_FILTERS
  );

  const [
    data,
    setData
  ] = useState<DiarioResponse | null>(
    null
  );

  const [
    loading,
    setLoading
  ] = useState(false);

  const [
    erro,
    setErro
  ] = useState<string | null>(
    null
  );

  const [
    exporting,
    setExporting
  ] = useState(false);

  const tableRef =
    useRef<HTMLDivElement | null>(
      null
    );

  const chartRefs = useRef<
    Record<
      string,
      HTMLDivElement | null
    >
  >({});

  async function load() {
    try {
      setLoading(true);
      setErro(null);

      if (
        filters.dow_idx.length ===
        0
      ) {
        setData(null);
        setErro(
          "Selecione pelo menos um dia da semana."
        );
        return;
      }

      const requestFilters =
        buildDiarioFilters(filters);

      const response =
        await getDiario(
          praca,
          requestFilters
        );

      setData(response);

      if (!response.success) {
        setErro(
          response.message ||
            "Não foi possível calcular o Diário."
        );
      }
    } catch (error) {
      setData(null);

      setErro(
        error instanceof Error
          ? error.message
          : "Erro ao carregar Diário."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [praca]);

  const programas = useMemo(
    () => data?.programas ?? [],
    [data]
  );

  const programCharts = useMemo(
    () => data?.program_charts ?? [],
    [data]
  );

  const filterSubtitle =
    useMemo(
      () =>
        buildFilterSubtitle(
          praca,
          filters
        ),
      [praca, filters]
    );

  async function handleExportPpt() {
    if (
      !data ||
      !tableRef.current
    ) {
      setErro(
        "Carregue os dados antes de exportar."
      );
      return;
    }

    try {
      setExporting(true);
      setErro(null);

      const pptxModule =
        await import("pptxgenjs");

      const PptxGenJS =
        pptxModule.default;

      const pptx =
        new PptxGenJS();

      pptx.layout = "LAYOUT_WIDE";
      pptx.author = "GloboSpot";
      pptx.company = "Grupo EP";
      pptx.subject =
        "Diário de audiência";
      pptx.title = `Diário — ${formatPraca(
        praca
      )}`;

      await addCapturedSlide(
        pptx,
        "Diário — Programas do período",
        filterSubtitle,
        tableRef.current,
        3
      );

      for (
        const chart of programCharts
      ) {
        const node =
          chartRefs.current[
            chart.programa
          ];

        if (!node) {
          continue;
        }

        await addCapturedSlide(
          pptx,
          chart.programa,
          `${filterSubtitle} • Janela ${chart.chart_start_label} a ${chart.chart_end_label}`,
          node,
          5
        );
      }

      const fileName = [
        "diario",
        safeFilePart(
          formatPraca(praca)
        ),
        safeFilePart(
          filters.ref_start
        ),
        safeFilePart(
          filters.ref_end
        )
      ].join("-");

      await pptx.writeFile({
        fileName: `${fileName}.pptx`
      });
    } catch (error) {
      console.error(error);

      setErro(
        error instanceof Error
          ? `Não foi possível exportar o PowerPoint: ${error.message}`
          : "Não foi possível exportar o PowerPoint."
      );
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="min-w-0 space-y-5 [container-type:inline-size]">
      <section className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-globospot-blue2">
            <CalendarRange className="h-4 w-4" />
            Visão diária
          </div>

          <h1 className="mt-2 text-3xl font-black tracking-tight text-white">
            Diário de audiência
          </h1>

          <p className="mt-2 max-w-3xl text-sm text-globospot-muted">
            Tabela completa da programação e curvas automáticas dos programas presentes na grade,
            com 15 minutos antes e 15 minutos depois de cada faixa.
          </p>
        </div>

        <button
          type="button"
          onClick={
            handleExportPpt
          }
          disabled={
            exporting ||
            loading ||
            !data?.success
          }
          className="inline-flex min-w-[220px] items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-3 text-sm font-black text-white shadow-card transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {exporting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <FileDown className="h-4 w-4" />
          )}

          {exporting
            ? "Gerando PowerPoint..."
            : "Exportar PowerPoint"}
        </button>
      </section>

      <GlobalFilters
        praca={praca}
        filters={filters}
        onPracaChange={
          setPraca
        }
        onFiltersChange={
          setFilters
        }
        onApply={load}
        showTimeRange={false}
        title="Filtros do Diário"
        subtitle="Escolha praça, períodos e dias da semana. As janelas horárias dos gráficos são definidas automaticamente pela grade."
      />

      {erro && (
        <div className="rounded-3xl border border-globospot-red/25 bg-globospot-red/10 p-4 text-sm font-semibold text-globospot-red">
          {erro}
        </div>
      )}

      {loading ? (
        <LoadingState />
      ) : (
        <>
          <div ref={tableRef}>
            <ChartCard
              title="Programas do período"
              subtitle="Fonte maior e colunas mais compactas. A média considera as ocorrências válidas de cada programa na grade."
              right={
                <div className="flex items-center gap-2 rounded-xl bg-white/5 px-3 py-2 text-xs font-bold text-globospot-muted">
                  <Table2 className="h-4 w-4" />
                  {programas.length} programas
                </div>
              }
            >
              <div className="overflow-hidden rounded-3xl border border-white/10">
                <div className="overflow-x-auto">
                  <DiarioTable
                    programas={
                      programas
                    }
                  />
                </div>
              </div>
            </ChartCard>
          </div>

          <section>
            <div className="mb-4 flex flex-col justify-between gap-2 md:flex-row md:items-end">
              <div>
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-globospot-blue2">
                  <LineChart className="h-4 w-4" />
                  Curvas por programa
                </div>

                <h2 className="mt-2 text-2xl font-black text-white">
                  Janela automática da grade
                </h2>

                <p className="mt-1 text-sm text-globospot-muted">
                  Cada gráfico mostra 15 minutos antes, a duração média do programa e
                  15 minutos depois.
                </p>
              </div>

              <div className="text-xs text-globospot-muted">
                {programCharts.length} gráfico{programCharts.length === 1 ? "" : "s"} definido{programCharts.length === 1 ? "" : "s"} pela grade da referência
              </div>
            </div>

            {programCharts.length >
            0 ? (
              <div className="grid grid-cols-1 gap-4 [@container(min-width:64rem)]:grid-cols-2">
                {programCharts.map(
                  (chart) => (
                    <div
                      key={
                        chart.programa
                      }
                      ref={(node) => {
                        chartRefs.current[
                          chart.programa
                        ] = node;
                      }}
                    >
                      <ProgramChartPanel
                        chart={
                          chart
                        }
                      />
                    </div>
                  )
                )}
              </div>
            ) : (
              <div className="glass-panel rounded-3xl p-6 text-sm text-globospot-muted">
                Nenhum programa candidato foi encontrado na grade do período de
                referência.
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function DiarioTable({
  programas
}: {
  programas: DiarioProgramRow[];
}) {
  return (
    <table className="w-full min-w-[640px] table-fixed border-collapse text-sm lg:text-base">
      <colgroup>
        <col className="w-[40%]" />
        <col className="w-[15%]" />
        <col className="w-[15%]" />
        <col className="w-[15%]" />
        <col className="w-[15%]" />
      </colgroup>

      <thead className="sticky top-0 z-10 bg-[#0D223D]">
        <tr className="text-left">
          {[
            "Programa",
            "Horário",
            "Referência",
            "Comparativo",
            "Variação"
          ].map((header) => (
            <th
              key={header}
              className="px-3 py-2 text-xs font-black uppercase tracking-wide text-globospot-muted"
            >
              {header}
            </th>
          ))}
        </tr>
      </thead>

      <tbody className="bg-[#0B1D35]">
        {programas.map(
          (row, index) => (
            <DiarioRow
              key={`${row.programa}-${row.start_min}-${row.end_min}-${index}`}
              row={row}
            />
          )
        )}

        {programas.length ===
          0 && (
          <tr>
            <td
              colSpan={5}
              className="px-3 py-10 text-center text-base text-globospot-muted"
            >
              Nenhum programa disponível para os filtros selecionados.
            </td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

function DiarioRow({
  row
}: {
  row: DiarioProgramRow;
}) {
  return (
    <tr className="border-t border-white/10 transition hover:bg-white/[0.03]">
      <td className="break-words px-3 py-2 font-bold text-white">
        {row.programa}
      </td>

      <td className="whitespace-nowrap px-3 py-2 font-semibold text-globospot-muted">
        {row.hora_inicio}–
        {row.hora_fim}
      </td>

      <td className="whitespace-nowrap px-3 py-2 font-bold text-white">
        {formatNumber(
          row.ref_value
        )}
      </td>

      <td className="whitespace-nowrap px-3 py-2 font-bold text-white">
        {formatNumber(
          row.comp_value
        )}
      </td>

      <td className="whitespace-nowrap px-3 py-2">
        <span
          className={[
            "inline-flex min-w-[64px] justify-center rounded-xl px-2 py-1.5 font-black leading-none",
            variationClass(
              row.delta_pct
            ),
            variationBgClass(
              row.delta_pct
            )
          ].join(" ")}
        >
          {formatPct(
            row.delta_pct
          )}
        </span>
      </td>
    </tr>
  );
}

function ProgramChartPanel({
  chart
}: {
  chart: DiarioProgramChart;
}) {
  const chartOption =
    useMemo(
      () =>
        createProgramChartOption(
          chart
        ),
      [chart]
    );

  return (
    <ChartCard
      title={chart.programa}
      subtitle={`Gráfico de ${chart.chart_start_label} a ${chart.chart_end_label} • Programa destacado de ${chart.hora_inicio} a ${chart.hora_fim}`}
      right={
        <span
          className={[
            "rounded-xl px-3 py-2 text-sm font-black",
            variationClass(
              chart.delta_pct
            ),
            variationBgClass(
              chart.delta_pct
            )
          ].join(" ")}
        >
          {formatPct(
            chart.delta_pct
          )}
        </span>
      }
    >
      <div className="mb-3 grid grid-cols-1 gap-2 [@container(min-width:27rem)]:grid-cols-3">
        <ProgramMetric
          label="Referência do Programa"
          value={formatNumber(
            chart.ref_value
          )}
        />

        <ProgramMetric
          label="Comparativo do Programa"
          value={formatNumber(
            chart.comp_value
          )}
        />

        <ProgramMetric
          label="Faixa Horária do Programa"
          value={`${chart.hora_inicio}–${chart.hora_fim}`}
        />
      </div>

      <div className="overflow-hidden rounded-2xl bg-white p-2">
        <ReactECharts
          option={chartOption}
          style={{ height: "clamp(300px, 48vh, 430px)" }}
          opts={{
            renderer: "svg"
          }}
          notMerge
          lazyUpdate
        />
      </div>
    </ChartCard>
  );
}

function ProgramMetric({
  label,
  value
}: {
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.035] px-3 py-2.5">
      <div className="text-[11px] font-bold uppercase tracking-wide text-globospot-muted">
        {label}
      </div>

      <div className="mt-1 text-lg font-black text-white">
        {value}
      </div>
    </div>
  );
}
