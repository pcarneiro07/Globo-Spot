// frontend/src/pages/PracaCadernoPage.tsx

import {
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode
} from "react";
import {
  Activity,
  BarChart3,
  CalendarDays,
  Database,
  FileSpreadsheet,
  RefreshCw
} from "lucide-react";

import ChartCard from "../components/ChartCard";
import LoadingState from "../components/LoadingState";
import {
  getPracaCadernoAvailability,
  getPracaCadernoComparison
} from "../services/api";
import type {
  CadernoFilters,
  PracaCadernoAvailabilityItem,
  PracaCadernoBlockPoint,
  PracaCadernoComparisonResponse
} from "../types/globospot";


type ChartMode = "normalizado" | "original";
type NumericBlockKey = Exclude<
  keyof PracaCadernoBlockPoint,
  "start_min" | "end_min" | "label"
>;

const DAYS = [
  { value: 0, label: "Seg" },
  { value: 1, label: "Ter" },
  { value: 2, label: "Qua" },
  { value: 3, label: "Qui" },
  { value: 4, label: "Sex" },
  { value: 5, label: "Sáb" },
  { value: 6, label: "Dom" }
];

const EMPTY_FILTERS: CadernoFilters = {
  ref_start: "",
  ref_end: "",
  comp_start: "",
  comp_end: "",
  dow_idx: [0, 1, 2, 3, 4, 5, 6],
  min_start: 360,
  min_end: 1785
};

function parseDateOnly(value: string): Date {
  return new Date(`${value}T12:00:00`);
}

function formatDateInput(value: Date): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addDays(value: string, days: number): string {
  const date = parseDateOnly(value);
  date.setDate(date.getDate() + days);
  return formatDateInput(date);
}

function formatDateBr(value?: string | null): string {
  if (!value) return "—";
  return parseDateOnly(value).toLocaleDateString("pt-BR");
}

function formatMinute(minute: number | null | undefined): string {
  if (minute === null || minute === undefined || Number.isNaN(minute)) return "—";
  const hour = Math.floor(minute / 60);
  const min = minute % 60;
  return `${String(hour).padStart(2, "0")}:${String(min).padStart(2, "0")}`;
}

function formatNumber(value: number | null | undefined, decimals = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("pt-BR", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals
  });
}

function formatCorrelation(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("pt-BR", {
    minimumFractionDigits: 3,
    maximumFractionDigits: 3
  });
}

function meanValues(
  values: Array<number | null | undefined>
): number | null {
  const validValues = values.filter(
    (value): value is number =>
      value !== null &&
      value !== undefined &&
      Number.isFinite(value)
  );

  if (validValues.length === 0) return null;

  return (
    validValues.reduce((sum, value) => sum + value, 0) /
    validValues.length
  );
}

function calculateVariationPercent(
  referenceValue: number | null,
  comparisonValue: number | null
): number | null {
  if (
    referenceValue === null ||
    comparisonValue === null ||
    !Number.isFinite(referenceValue) ||
    !Number.isFinite(comparisonValue) ||
    comparisonValue === 0
  ) {
    return null;
  }

  return ((referenceValue - comparisonValue) / comparisonValue) * 100;
}

function formatSignedPercent(
  value: number | null | undefined
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value)
  ) {
    return "—";
  }

  return (
    value.toLocaleString("pt-BR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
      signDisplay: "always"
    }) + "%"
  );
}

function buildTimeOptions(firstMinute: number, lastMinute: number): number[] {
  const first = Math.ceil(firstMinute / 15) * 15;
  const last = Math.floor(lastMinute / 15) * 15;
  const values: number[] = [];

  for (let minute = first; minute <= last; minute += 15) {
    values.push(minute);
  }

  return values;
}

function getFiniteValues(
  points: PracaCadernoBlockPoint[],
  keys: NumericBlockKey[]
): number[] {
  const values: number[] = [];

  for (const point of points) {
    for (const key of keys) {
      const value = point[key];
      if (typeof value === "number" && Number.isFinite(value)) values.push(value);
    }
  }

  return values;
}

function paddedDomain(values: number[], includeZero = false): [number, number] {
  if (!values.length) return [0, 1];

  let min = Math.min(...values);
  let max = Math.max(...values);

  if (includeZero) min = Math.min(0, min);

  if (min === max) {
    const padding = Math.abs(min || 1) * 0.1;
    return [min - padding, max + padding];
  }

  const padding = (max - min) * 0.08;
  return [min - padding, max + padding];
}

function smoothPath(
  points: PracaCadernoBlockPoint[],
  key: NumericBlockKey,
  xScale: (minute: number) => number,
  yScale: (value: number) => number
): string {
  type PlotPoint = {
    x: number;
    y: number;
    startMin: number;
    endMin: number;
  };

  const segments: PlotPoint[][] = [];
  let currentSegment: PlotPoint[] = [];
  let previousEnd: number | null = null;

  const flushSegment = () => {
    if (currentSegment.length > 0) {
      // Cada valor representa todo o bloco de 15 minutos. O ponto fica
      // ancorado no início do bloco e o último valor é prolongado até o
      // limite exclusivo do bloco, evitando a aparência de curva cortada.
      const lastPoint = currentSegment[currentSegment.length - 1];
      const segmentEnd = lastPoint.endMin + 1;

      if (segmentEnd > lastPoint.startMin) {
        currentSegment.push({
          ...lastPoint,
          x: xScale(segmentEnd),
          startMin: segmentEnd,
          endMin: segmentEnd
        });
      }

      segments.push(currentSegment);
      currentSegment = [];
    }
  };

  for (const point of points) {
    const value = point[key];

    if (typeof value !== "number" || !Number.isFinite(value)) {
      flushSegment();
      previousEnd = null;
      continue;
    }

    const contiguous = previousEnd === null || previousEnd === point.start_min;

    if (!contiguous) {
      flushSegment();
    }

    currentSegment.push({
      x: xScale(point.start_min),
      y: yScale(value),
      startMin: point.start_min,
      endMin: point.end_min
    });

    previousEnd = point.end_min + 1;
  }

  flushSegment();

  return segments
    .map((segment) => {
      if (segment.length === 1) {
        const point = segment[0];
        return `M${point.x.toFixed(2)},${point.y.toFixed(2)}`;
      }

      if (segment.length === 2) {
        return [
          `M${segment[0].x.toFixed(2)},${segment[0].y.toFixed(2)}`,
          `L${segment[1].x.toFixed(2)},${segment[1].y.toFixed(2)}`
        ].join(" ");
      }

      /*
       * Interpolação cúbica monotônica (Fritsch–Carlson).
       *
       * Diferentemente da curva Catmull-Rom anterior, esta suavização não
       * cria vales ou picos artificiais entre dois blocos. A linha continua
       * suave, mas permanece dentro do intervalo real dos pontos agregados.
       */
      const count = segment.length;
      const slopes = new Array<number>(count - 1).fill(0);
      const tangents = new Array<number>(count).fill(0);

      for (let index = 0; index < count - 1; index += 1) {
        const dx = segment[index + 1].x - segment[index].x;
        slopes[index] = dx === 0 ? 0 : (segment[index + 1].y - segment[index].y) / dx;
      }

      tangents[0] = slopes[0];
      tangents[count - 1] = slopes[count - 2];

      for (let index = 1; index < count - 1; index += 1) {
        const previousSlope = slopes[index - 1];
        const nextSlope = slopes[index];

        if (
          previousSlope === 0 ||
          nextSlope === 0 ||
          Math.sign(previousSlope) !== Math.sign(nextSlope)
        ) {
          tangents[index] = 0;
          continue;
        }

        const previousWidth = segment[index].x - segment[index - 1].x;
        const nextWidth = segment[index + 1].x - segment[index].x;
        const weight1 = 2 * nextWidth + previousWidth;
        const weight2 = nextWidth + 2 * previousWidth;

        tangents[index] =
          (weight1 + weight2) /
          (weight1 / previousSlope + weight2 / nextSlope);
      }

      let path = `M${segment[0].x.toFixed(2)},${segment[0].y.toFixed(2)}`;

      for (let index = 0; index < count - 1; index += 1) {
        const current = segment[index];
        const next = segment[index + 1];
        const width = next.x - current.x;

        const control1X = current.x + width / 3;
        const control1Y = current.y + (tangents[index] * width) / 3;
        const control2X = next.x - width / 3;
        const control2Y = next.y - (tangents[index + 1] * width) / 3;

        path += [
          " C",
          `${control1X.toFixed(2)},${control1Y.toFixed(2)}`,
          `${control2X.toFixed(2)},${control2Y.toFixed(2)}`,
          `${next.x.toFixed(2)},${next.y.toFixed(2)}`
        ].join(" ");
      }

      return path;
    })
    .join(" ");
}

interface ComparisonChartProps {
  response: PracaCadernoComparisonResponse;
  mode: ChartMode;
}

function ComparisonChart({ response, mode }: ComparisonChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [hovered, setHovered] = useState<PracaCadernoBlockPoint | null>(null);
  const [tooltipPosition, setTooltipPosition] = useState({ x: 0, y: 0 });

  const width = 1200;
  const height = 430;
  const padding = { left: 72, right: 72, top: 28, bottom: 54 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;

  // O gráfico usa os blocos de 15 minutos retornados pelo backend.
  // As linhas são suavizadas apenas na apresentação; os valores e tooltips
  // continuam correspondendo exatamente a cada bloco agregado de 15 minutos.
  const points = response.blocks;
  const minMinute = points[0]?.start_min ?? response.filters.min_start;
  const maxMinute =
    points.length > 0
      ? (points[points.length - 1]?.end_min ?? response.filters.min_end) + 1
      : response.filters.min_end + 15;
  const minuteSpan = Math.max(1, maxMinute - minMinute);

  const xScale = (minute: number) =>
    padding.left + ((minute - minMinute) / minuteSpan) * plotWidth;

  const normalizedKeys: NumericBlockKey[] = [
    "spot_ref_index",
    "instar_ref_index",
    "spot_comp_index",
    "instar_comp_index"
  ];

  const spotRawKeys: NumericBlockKey[] = ["spot_ref", "spot_comp"];
  const ibopeRawKeys: NumericBlockKey[] = ["instar_ref", "instar_comp"];

  const [normalizedMin, normalizedMax] = paddedDomain(
    getFiniteValues(points, normalizedKeys)
  );
  const [spotMin, spotMax] = paddedDomain(
    getFiniteValues(points, spotRawKeys),
    true
  );
  const [ibopeMin, ibopeMax] = paddedDomain(
    getFiniteValues(points, ibopeRawKeys),
    true
  );

  const leftDomain: [number, number] =
    mode === "normalizado"
      ? [normalizedMin, normalizedMax]
      : [spotMin, spotMax];

  const rightDomain: [number, number] =
    mode === "normalizado"
      ? [normalizedMin, normalizedMax]
      : [ibopeMin, ibopeMax];

  const yScaleLeft = (value: number) =>
    padding.top +
    (1 -
      (value - leftDomain[0]) /
        Math.max(1e-9, leftDomain[1] - leftDomain[0])) *
      plotHeight;

  const yScaleRight = (value: number) =>
    padding.top +
    (1 -
      (value - rightDomain[0]) /
        Math.max(1e-9, rightDomain[1] - rightDomain[0])) *
      plotHeight;

  const series =
    mode === "normalizado"
      ? [
          {
            key: "spot_ref_index" as NumericBlockKey,
            label: "Spot — Referência",
            color: "#2563eb",
            dash: ""
          },
          {
            key: "instar_ref_index" as NumericBlockKey,
            label: "Ibope — Referência",
            color: "#f97316",
            dash: ""
          },
          {
            key: "spot_comp_index" as NumericBlockKey,
            label: "Spot — Comparativo",
            color: "#60a5fa",
            dash: "8 6"
          },
          {
            key: "instar_comp_index" as NumericBlockKey,
            label: "Ibope — Comparativo",
            color: "#fdba74",
            dash: "8 6"
          }
        ]
      : [
          {
            key: "spot_ref" as NumericBlockKey,
            label: "Spot — Referência",
            color: "#2563eb",
            dash: "",
            axis: "left"
          },
          {
            key: "instar_ref" as NumericBlockKey,
            label: "Ibope — Referência",
            color: "#f97316",
            dash: "",
            axis: "right"
          },
          {
            key: "spot_comp" as NumericBlockKey,
            label: "Spot — Comparativo",
            color: "#60a5fa",
            dash: "8 6",
            axis: "left"
          },
          {
            key: "instar_comp" as NumericBlockKey,
            label: "Ibope — Comparativo",
            color: "#fdba74",
            dash: "8 6",
            axis: "right"
          }
        ];

  const yTicks = Array.from({ length: 6 }, (_, index) => index / 5);
  const firstHourTick = Math.ceil(minMinute / 60) * 60;
  const xTickSet = new Set<number>([minMinute, maxMinute]);

  for (let minute = firstHourTick; minute <= maxMinute; minute += 60) {
    xTickSet.add(minute);
  }

  const xTicks = Array.from(xTickSet).sort((left, right) => left - right);

  function handleMouseMove(event: ReactMouseEvent<SVGSVGElement>) {
    if (!points.length) {
      setHovered(null);
      return;
    }

    const rect = event.currentTarget.getBoundingClientRect();
    const relativeX = ((event.clientX - rect.left) / rect.width) * width;
    const boundedX = Math.max(
      padding.left,
      Math.min(width - padding.right, relativeX)
    );
    const minute =
      minMinute + ((boundedX - padding.left) / plotWidth) * minuteSpan;

    const exact = points.find(
      (point) => minute >= point.start_min && minute < point.end_min + 1
    );

    const nearest =
      exact ??
      points.reduce((best, point) => {
        const bestDistance = Math.abs(best.start_min - minute);
        const pointDistance = Math.abs(point.start_min - minute);
        return pointDistance < bestDistance ? point : best;
      }, points[0]);

    setHovered(nearest ?? null);
    setTooltipPosition({
      x: event.clientX - rect.left,
      y: event.clientY - rect.top
    });
  }

  function tooltipRow(
    label: string,
    value: number | null,
    color: string,
    suffix = ""
  ) {
    return (
      <div className="flex items-center justify-between gap-4 text-xs">
        <span className="flex items-center gap-2 text-globospot-muted">
          <span
            className="h-2 w-2 rounded-full"
            style={{ backgroundColor: color }}
          />
          {label}
        </span>
        <strong>
          {formatNumber(value, suffix === "%" ? 2 : 1)}
          {value !== null ? suffix : ""}
        </strong>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full overflow-hidden rounded-2xl bg-white p-2"
    >
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full select-none"
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHovered(null)}
      >
        <rect x="0" y="0" width={width} height={height} fill="#ffffff" />

        {yTicks.map((fraction) => {
          const y = padding.top + (1 - fraction) * plotHeight;
          const leftValue =
            leftDomain[0] + fraction * (leftDomain[1] - leftDomain[0]);
          const rightValue =
            rightDomain[0] + fraction * (rightDomain[1] - rightDomain[0]);

          return (
            <g key={`y-${fraction}`}>
              <line
                x1={padding.left}
                x2={width - padding.right}
                y1={y}
                y2={y}
                stroke="#e5e7eb"
                strokeWidth="1"
              />
              <text
                x={padding.left - 12}
                y={y + 4}
                textAnchor="end"
                fontSize="11"
                fill="#4b5563"
              >
                {formatNumber(leftValue, 0)}
              </text>
              {mode === "original" && (
                <text
                  x={width - padding.right + 12}
                  y={y + 4}
                  textAnchor="start"
                  fontSize="11"
                  fill="#9a3412"
                >
                  {formatNumber(rightValue, 1)}
                </text>
              )}
            </g>
          );
        })}

        {xTicks.map((minute) => {
          const x = xScale(minute);
          return (
            <g key={`x-${minute}`}>
              <line
                x1={x}
                x2={x}
                y1={padding.top}
                y2={height - padding.bottom}
                stroke="#f1f5f9"
                strokeWidth="1"
              />
              <text
                x={x}
                y={height - 20}
                textAnchor="middle"
                fontSize="11"
                fill="#4b5563"
              >
                {formatMinute(minute)}
              </text>
            </g>
          );
        })}

        {mode === "normalizado" && (
          <line
            x1={padding.left}
            x2={width - padding.right}
            y1={yScaleLeft(100)}
            y2={yScaleLeft(100)}
            stroke="#94a3b8"
            strokeDasharray="4 5"
            strokeWidth="1.4"
          />
        )}

        {series.map((item) => {
          const yScale =
            mode === "original" && "axis" in item && item.axis === "right"
              ? yScaleRight
              : yScaleLeft;
          const path = smoothPath(points, item.key, xScale, yScale);

          return (
            <path
              key={item.key}
              d={path}
              fill="none"
              stroke={item.color}
              strokeWidth={item.key.includes("instar") ? 2.6 : 3.2}
              strokeDasharray={item.dash}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          );
        })}

        {hovered && (
          <line
            x1={xScale(hovered.start_min)}
            x2={xScale(hovered.start_min)}
            y1={padding.top}
            y2={height - padding.bottom}
            stroke="#111827"
            strokeOpacity="0.35"
            strokeDasharray="3 4"
          />
        )}

        <text
          x={18}
          y={height / 2}
          transform={`rotate(-90 18 ${height / 2})`}
          textAnchor="middle"
          fontSize="12"
          fontWeight="700"
          fill="#1e3a8a"
        >
          {mode === "normalizado" ? "Índice base 100" : "Spot — TVs Únicas"}
        </text>

        {mode === "original" && (
          <text
            x={width - 18}
            y={height / 2}
            transform={`rotate(90 ${width - 18} ${height / 2})`}
            textAnchor="middle"
            fontSize="12"
            fontWeight="700"
            fill="#9a3412"
          >
            Ibope — Rat%
          </text>
        )}
      </svg>

      <div className="mt-2 flex flex-wrap justify-center gap-x-5 gap-y-2 px-3 pb-2">
        {series.map((item) => (
          <div
            key={item.key}
            className="flex items-center gap-2 text-xs font-semibold text-slate-700"
          >
            <span
              className="h-0.5 w-7"
              style={{
                backgroundColor: item.color,
                backgroundImage: item.dash
                  ? `repeating-linear-gradient(to right, ${item.color} 0 7px, transparent 7px 12px)`
                  : undefined
              }}
            />
            {item.label}
          </div>
        ))}
      </div>

      {hovered && (
        <div
          className="pointer-events-none absolute z-20 min-w-[270px] rounded-2xl border border-slate-200 bg-white/95 p-3 shadow-xl backdrop-blur"
          style={{
            left: Math.min(
              tooltipPosition.x + 14,
              (containerRef.current?.clientWidth ?? 500) - 290
            ),
            top: Math.max(8, tooltipPosition.y - 90)
          }}
        >
          <div className="mb-2 text-sm font-black text-slate-900">
            {hovered.label}
          </div>
          <div className="space-y-1.5">
            {mode === "normalizado" ? (
              <>
                {tooltipRow(
                  "Spot — Referência",
                  hovered.spot_ref_index,
                  "#2563eb"
                )}
                {tooltipRow(
                  "Ibope — Referência",
                  hovered.instar_ref_index,
                  "#f97316"
                )}
                {tooltipRow(
                  "Spot — Comparativo",
                  hovered.spot_comp_index,
                  "#60a5fa"
                )}
                {tooltipRow(
                  "Ibope — Comparativo",
                  hovered.instar_comp_index,
                  "#fdba74"
                )}
                <div className="my-2 border-t border-slate-200" />
                {tooltipRow(
                  "Spot bruto — Ref.",
                  hovered.spot_ref,
                  "#2563eb"
                )}
                {tooltipRow(
                  "Ibope bruto — Ref.",
                  hovered.instar_ref,
                  "#f97316",
                  "%"
                )}
              </>
            ) : (
              <>
                {tooltipRow(
                  "Spot — Referência",
                  hovered.spot_ref,
                  "#2563eb"
                )}
                {tooltipRow(
                  "Ibope — Referência",
                  hovered.instar_ref,
                  "#f97316",
                  "%"
                )}
                {tooltipRow(
                  "Spot — Comparativo",
                  hovered.spot_comp,
                  "#60a5fa"
                )}
                {tooltipRow(
                  "Ibope — Comparativo",
                  hovered.instar_comp,
                  "#fdba74",
                  "%"
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}


interface MetricCardProps {
  title: string;
  value: string;
  subtitle: string;
  icon: ReactNode;
}

function MetricCard({ title, value, subtitle, icon }: MetricCardProps) {
  return (
    <div className="glass-panel rounded-3xl p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-sm text-globospot-muted">{title}</div>
          <div className="mt-2 text-3xl font-black">{value}</div>
          <div className="mt-1 text-xs text-globospot-muted">{subtitle}</div>
        </div>
        <div className="rounded-2xl bg-globospot-blue/15 p-3 text-globospot-blue2">
          {icon}
        </div>
      </div>
    </div>
  );
}

export default function PracaCadernoPage() {
  const [availability, setAvailability] = useState<PracaCadernoAvailabilityItem[]>([]);
  const [selectedCaderno, setSelectedCaderno] = useState("");
  const [filters, setFilters] = useState<CadernoFilters>(EMPTY_FILTERS);
  const [response, setResponse] = useState<PracaCadernoComparisonResponse | null>(null);
  const [mode, setMode] = useState<ChartMode>("normalizado");
  const [loadingAvailability, setLoadingAvailability] = useState(true);
  const [loadingComparison, setLoadingComparison] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedItem = useMemo(
    () => availability.find((item) => item.caderno === selectedCaderno) ?? null,
    [availability, selectedCaderno]
  );

  const variationSummary = useMemo(() => {
    if (!response) return null;

    const spotComparableBlocks = response.blocks.filter(
      (row) =>
        row.spot_ref !== null &&
        row.spot_comp !== null &&
        Number.isFinite(row.spot_ref) &&
        Number.isFinite(row.spot_comp)
    );

    const ibopeComparableBlocks = response.blocks.filter(
      (row) =>
        row.instar_ref !== null &&
        row.instar_comp !== null &&
        Number.isFinite(row.instar_ref) &&
        Number.isFinite(row.instar_comp)
    );

    const spotRefMean = meanValues(
      spotComparableBlocks.map((row) => row.spot_ref)
    );
    const spotCompMean = meanValues(
      spotComparableBlocks.map((row) => row.spot_comp)
    );
    const ibopeRefMean = meanValues(
      ibopeComparableBlocks.map((row) => row.instar_ref)
    );
    const ibopeCompMean = meanValues(
      ibopeComparableBlocks.map((row) => row.instar_comp)
    );

    return {
      spotRefMean,
      spotCompMean,
      ibopeRefMean,
      ibopeCompMean,
      spotVariation: calculateVariationPercent(
        spotRefMean,
        spotCompMean
      ),
      ibopeVariation: calculateVariationPercent(
        ibopeRefMean,
        ibopeCompMean
      )
    };
  }, [response]);

  const timeOptions = useMemo(() => {
    const first = selectedItem?.first_minute ?? 360;
    const last = selectedItem?.last_minute ?? 1785;
    return buildTimeOptions(first, last);
  }, [selectedItem]);

  async function runComparison(
    item: PracaCadernoAvailabilityItem,
    nextFilters: CadernoFilters
  ) {
    try {
      setLoadingComparison(true);
      setError(null);
      const data = await getPracaCadernoComparison(
        item.caderno,
        item.praca,
        nextFilters
      );
      setResponse(data);

      if (!data.success) setError(data.message ?? "Não foi possível calcular a comparação.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Erro ao calcular a comparação.");
      setResponse(null);
    } finally {
      setLoadingComparison(false);
    }
  }

  useEffect(() => {
    let mounted = true;

    async function loadAvailability() {
      try {
        setLoadingAvailability(true);
        const data = await getPracaCadernoAvailability();
        if (!mounted) return;

        const validItems = data.items.filter(
          (item) => item.first_available && item.last_available && item.rows > 0
        );
        setAvailability(validItems);

        const first = validItems[0];
        if (!first || !first.first_available || !first.last_available) return;

        setSelectedCaderno(first.caderno);

        const refStart = first.last_available;
        const refEnd = first.last_available;
        const compEndCandidate = addDays(first.last_available, -1);
        const compStartCandidate = addDays(first.last_available, -6);
        const compStart =
          compStartCandidate < first.first_available ? first.first_available : compStartCandidate;
        const compEnd =
          compEndCandidate < first.first_available ? first.first_available : compEndCandidate;

        const nextFilters: CadernoFilters = {
          ref_start: refStart,
          ref_end: refEnd,
          comp_start: compStart,
          comp_end: compEnd,
          dow_idx: [0, 1, 2, 3, 4, 5, 6],
          min_start: first.first_minute ?? 360,
          min_end: first.last_minute ?? 1785
        };

        setFilters(nextFilters);
        await runComparison(first, nextFilters);
      } catch (cause) {
        if (mounted) {
          setError(cause instanceof Error ? cause.message : "Erro ao carregar cadernos Ibope.");
        }
      } finally {
        if (mounted) setLoadingAvailability(false);
      }
    }

    loadAvailability();

    return () => {
      mounted = false;
    };
  }, []);

  function handleCadernoChange(caderno: string) {
    const item = availability.find((candidate) => candidate.caderno === caderno);
    setSelectedCaderno(caderno);
    setResponse(null);

    if (!item?.first_available || !item.last_available) return;

    const nextFilters: CadernoFilters = {
      ref_start: item.last_available,
      ref_end: item.last_available,
      comp_start: item.first_available,
      comp_end: addDays(item.last_available, -1),
      dow_idx: [0, 1, 2, 3, 4, 5, 6],
      min_start: item.first_minute ?? 360,
      min_end: item.last_minute ?? 1785
    };

    setFilters(nextFilters);
  }

  function toggleDay(day: number) {
    setFilters((current) => {
      const hasDay = current.dow_idx.includes(day);
      const nextDays = hasDay
        ? current.dow_idx.filter((value) => value !== day)
        : [...current.dow_idx, day].sort((a, b) => a - b);

      return { ...current, dow_idx: nextDays };
    });
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();

    if (!selectedItem) {
      setError("Selecione um caderno válido.");
      return;
    }

    if (!filters.ref_start || !filters.ref_end || !filters.comp_start || !filters.comp_end) {
      setError("Preencha os dois períodos.");
      return;
    }

    if (filters.dow_idx.length === 0) {
      setError("Selecione pelo menos um dia da semana.");
      return;
    }

    await runComparison(selectedItem, filters);
  }

  if (loadingAvailability) return <LoadingState label="Carregando cadernos Ibope..." />;

  if (!availability.length) {
    return (
      <div className="glass-panel rounded-3xl p-6">
        <h2 className="text-xl font-black">Comparação Praça Caderno</h2>
        <p className="mt-2 text-globospot-muted">
          Nenhum arquivo Ibope foi encontrado na pasta de dados configurada no backend.
        </p>
        {error && <p className="mt-3 text-sm text-globospot-red">{error}</p>}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <section>
        <h1 className="text-3xl font-black tracking-tight">Comparação Praça Caderno</h1>
        <p className="mt-2 max-w-4xl text-sm text-globospot-muted">
          Cruzamento do Spot agregado em blocos de 15 minutos com a audiência
          Ibope na mesma granularidade. O modo normalizado utiliza índice base
          100 calculado com a média combinada de referência e comparativo para
          cada fonte.
        </p>
      </section>

      <form onSubmit={handleSubmit} className="glass-panel space-y-5 rounded-3xl p-5">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Caderno</span>
            <select
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              value={selectedCaderno}
              onChange={(event) => handleCadernoChange(event.target.value)}
            >
              {availability.map((item) => (
                <option key={item.caderno} value={item.caderno}>
                  {item.caderno}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Praça vinculada</span>
            <input
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed opacity-80"
              value={selectedItem?.praca.replace("Eptv ", "") ?? "—"}
              disabled
            />
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Primeiro bloco</span>
            <select
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              value={filters.min_start}
              onChange={(event) =>
                setFilters((current) => ({ ...current, min_start: Number(event.target.value) }))
              }
            >
              {timeOptions.map((minute) => (
                <option key={minute} value={minute}>{formatMinute(minute)}</option>
              ))}
            </select>
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Último bloco</span>
            <select
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              value={filters.min_end}
              onChange={(event) =>
                setFilters((current) => ({ ...current, min_end: Number(event.target.value) }))
              }
            >
              {timeOptions.map((minute) => (
                <option key={minute} value={minute}>{formatMinute(minute)}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Referência — início</span>
            <input
              type="date"
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              min={selectedItem?.first_available ?? undefined}
              max={selectedItem?.last_available ?? undefined}
              value={filters.ref_start}
              onChange={(event) =>
                setFilters((current) => ({ ...current, ref_start: event.target.value }))
              }
            />
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Referência — fim</span>
            <input
              type="date"
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              min={selectedItem?.first_available ?? undefined}
              max={selectedItem?.last_available ?? undefined}
              value={filters.ref_end}
              onChange={(event) =>
                setFilters((current) => ({ ...current, ref_end: event.target.value }))
              }
            />
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Comparativo — início</span>
            <input
              type="date"
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              min={selectedItem?.first_available ?? undefined}
              max={selectedItem?.last_available ?? undefined}
              value={filters.comp_start}
              onChange={(event) =>
                setFilters((current) => ({ ...current, comp_start: event.target.value }))
              }
            />
          </label>

          <label className="space-y-2">
            <span className="text-xs font-bold uppercase tracking-wide text-globospot-muted">Comparativo — fim</span>
            <input
              type="date"
              className="w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm outline-none transition focus:border-globospot-blue focus:ring-2 focus:ring-globospot-blue/20 disabled:cursor-not-allowed"
              min={selectedItem?.first_available ?? undefined}
              max={selectedItem?.last_available ?? undefined}
              value={filters.comp_end}
              onChange={(event) =>
                setFilters((current) => ({ ...current, comp_end: event.target.value }))
              }
            />
          </label>
        </div>

        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="mb-2 text-xs font-bold uppercase tracking-wide text-globospot-muted">
              Dias da semana do caderno
            </div>
            <div className="flex flex-wrap gap-2">
              {DAYS.map((day) => {
                const active = filters.dow_idx.includes(day.value);
                return (
                  <button
                    key={day.value}
                    type="button"
                    onClick={() => toggleDay(day.value)}
                    className={`rounded-xl border px-3 py-2 text-sm font-bold transition ${
                      active
                        ? "border-globospot-blue bg-globospot-blue text-white"
                        : "border-white/15 bg-white/5 text-globospot-muted hover:bg-white/10"
                    }`}
                  >
                    {day.label}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="submit"
            disabled={loadingComparison}
            className="inline-flex min-w-[190px] items-center justify-center gap-2 rounded-2xl bg-globospot-blue px-5 py-3 font-black text-white transition hover:brightness-110 disabled:cursor-wait disabled:opacity-70"
          >
            <RefreshCw className={`h-4 w-4 ${loadingComparison ? "animate-spin" : ""}`} />
            Atualizar comparação
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-white/10 pt-4 text-xs text-globospot-muted">
          <span>Ibope disponível: <strong>{formatDateBr(selectedItem?.first_available)}</strong> a <strong>{formatDateBr(selectedItem?.last_available)}</strong></span>
          <span>{selectedItem?.distinct_days ?? 0} dias</span>
          <span>{selectedItem?.rows ?? 0} linhas de 15 minutos</span>
          <span>Arquivos: {selectedItem?.files.join(", ") || "—"}</span>
        </div>
      </form>

      {error && (
        <div className="rounded-2xl border border-globospot-red/30 bg-globospot-red/10 p-4 text-sm text-globospot-red">
          {error}
        </div>
      )}

      {loadingComparison && <LoadingState label="Cruzando Spot e Ibope..." />}

      {!loadingComparison && response && (
        <>
          <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              title="Variação Spot"
              value={formatSignedPercent(variationSummary?.spotVariation)}
              subtitle={`Referência: ${formatNumber(
                variationSummary?.spotRefMean,
                1
              )} · Comparativo: ${formatNumber(
                variationSummary?.spotCompMean,
                1
              )}`}
              icon={<Activity className="h-6 w-6" />}
            />
            <MetricCard
              title="Variação Ibope"
              value={formatSignedPercent(variationSummary?.ibopeVariation)}
              subtitle={`Referência: ${formatNumber(
                variationSummary?.ibopeRefMean,
                2
              )}% · Comparativo: ${formatNumber(
                variationSummary?.ibopeCompMean,
                2
              )}%`}
              icon={<BarChart3 className="h-6 w-6" />}
            />
            <MetricCard
              title="Dias na Referência"
              value={`${response.spot_days_ref} / ${response.instar_days_ref}`}
              subtitle="Spot / Ibope após os filtros"
              icon={<CalendarDays className="h-6 w-6" />}
            />
            <MetricCard
              title="Dias no Comparativo"
              value={`${response.spot_days_comp} / ${response.instar_days_comp}`}
              subtitle="Spot / Ibope após os filtros"
              icon={<Database className="h-6 w-6" />}
            />
          </section>

          <ChartCard
            title={`${response.caderno} × ${response.praca.replace("Eptv ", "")}`}
            subtitle={
              mode === "normalizado"
                ? "Índice base 100. Spot e Ibope agregados na mesma faixa de 15 minutos."
                : "Valores originais agregados em 15 minutos. Spot no eixo esquerdo e Rat% no eixo direito."
            }
            right={
              <div className="flex rounded-xl border border-white/10 bg-white/5 p-1">
                <button
                  type="button"
                  onClick={() => setMode("normalizado")}
                  className={`rounded-lg px-3 py-2 text-xs font-black transition ${
                    mode === "normalizado" ? "bg-globospot-blue text-white" : "text-globospot-muted"
                  }`}
                >
                  Base 100
                </button>
                <button
                  type="button"
                  onClick={() => setMode("original")}
                  className={`rounded-lg px-3 py-2 text-xs font-black transition ${
                    mode === "original" ? "bg-globospot-blue text-white" : "text-globospot-muted"
                  }`}
                >
                  Valores originais
                </button>
              </div>
            }
          >
            <ComparisonChart response={response} mode={mode} />
          </ChartCard>

          <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <div className="glass-panel rounded-3xl p-5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm text-globospot-muted">Base Spot</div>
                  <div className="mt-2 text-2xl font-black">{formatNumber(response.normalization.spot_base, 1)}</div>
                  <div className="mt-1 text-xs text-globospot-muted">TVs Únicas = índice 100</div>
                </div>
                <Database className="h-6 w-6 text-globospot-blue2" />
              </div>
            </div>
            <div className="glass-panel rounded-3xl p-5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm text-globospot-muted">Base Ibope</div>
                  <div className="mt-2 text-2xl font-black">{formatNumber(response.normalization.instar_base, 2)}%</div>
                  <div className="mt-1 text-xs text-globospot-muted">Rat% = índice 100</div>
                </div>
                <FileSpreadsheet className="h-6 w-6 text-orange-400" />
              </div>
            </div>
            <div className="glass-panel rounded-3xl p-5">
              <div className="text-sm text-globospot-muted">Spearman — Referência</div>
              <div className="mt-2 text-2xl font-black">{formatCorrelation(response.correlation_ref.spearman)}</div>
              <div className="mt-1 text-xs text-globospot-muted">Associação monotônica por faixa</div>
            </div>
            <div className="glass-panel rounded-3xl p-5">
              <div className="text-sm text-globospot-muted">Spearman — Comparativo</div>
              <div className="mt-2 text-2xl font-black">{formatCorrelation(response.correlation_comp.spearman)}</div>
              <div className="mt-1 text-xs text-globospot-muted">Associação monotônica por faixa</div>
            </div>
          </section>

          <ChartCard
            title="Comparação por bloco de 15 minutos"
            subtitle="Spot e Ibope alinhados pela mesma faixa de 15 minutos. O Spot representa a média dos registros minuto a minuto de cada bloco."
          >
            <div className="max-h-[620px] overflow-auto">
              <table className="table-base min-w-[1120px]">
                <thead className="sticky top-0 z-10">
                  <tr>
                    <th>Faixa</th>
                    <th>Spot Ref.</th>
                    <th>Ibope Ref.</th>
                    <th>Índice Spot Ref.</th>
                    <th>Índice Ibope Ref.</th>
                    <th>Spot Comp.</th>
                    <th>Ibope Comp.</th>
                    <th>Índice Spot Comp.</th>
                    <th>Índice Ibope Comp.</th>
                  </tr>
                </thead>
                <tbody>
                  {response.blocks.map((row) => (
                    <tr key={row.start_min}>
                      <td className="font-bold">{row.label}</td>
                      <td>{formatNumber(row.spot_ref, 1)}</td>
                      <td>{row.instar_ref === null ? "—" : `${formatNumber(row.instar_ref, 2)}%`}</td>
                      <td>{formatNumber(row.spot_ref_index, 1)}</td>
                      <td>{formatNumber(row.instar_ref_index, 1)}</td>
                      <td>{formatNumber(row.spot_comp, 1)}</td>
                      <td>{row.instar_comp === null ? "—" : `${formatNumber(row.instar_comp, 2)}%`}</td>
                      <td>{formatNumber(row.spot_comp_index, 1)}</td>
                      <td>{formatNumber(row.instar_comp_index, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}
