// frontend/src/pages/OverviewPage.tsx

import { useEffect, useMemo, useState } from "react";
import {
  CalendarDays,
  CheckCircle2,
  Database,
  Server,
  TriangleAlert
} from "lucide-react";

import ChartCard from "../components/ChartCard";
import LoadingState from "../components/LoadingState";
import StatusBadge from "../components/StatusBadge";
import { getDataAvailability, getHealth } from "../services/api";
import type {
  DataAvailabilityItem,
  DataAvailabilityResponse,
  HealthResponse
} from "../types/globospot";
import { formatNumber } from "../utils/format";


function formatDate(value?: string | null): string {
  if (!value) return "—";

  const datePart = value.slice(0, 10);
  const [year, month, day] = datePart.split("-");

  if (!year || !month || !day) return value;

  return `${day}/${month}/${year}`;
}


function shortPraca(value: string): string {
  return value.replace(/^Eptv\s+/i, "");
}


function statusLabel(item: DataAvailabilityItem): string {
  if (item.status === "atualizado") return "Atualizado";
  if (item.status === "sem_dados") return "Sem dados";
  if (item.status === "erro") return "Erro";

  if (item.days_lag === 1) return "1 dia atrás";
  if (typeof item.days_lag === "number") return `${item.days_lag} dias atrás`;

  return "Defasado";
}


function statusOk(item: DataAvailabilityItem): boolean {
  return item.status === "atualizado";
}


export default function OverviewPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [availability, setAvailability] =
    useState<DataAvailabilityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;

    async function load() {
      try {
        setLoading(true);

        const [healthResponse, availabilityResponse] = await Promise.all([
          getHealth(),
          getDataAvailability()
        ]);

        if (!mounted) return;

        setHealth(healthResponse);
        setAvailability(availabilityResponse);
        setErro(null);
      } catch (error) {
        if (!mounted) return;

        setErro(
          error instanceof Error
            ? error.message
            : "Erro ao carregar a disponibilidade das bases."
        );
      } finally {
        if (mounted) setLoading(false);
      }
    }

    load();

    return () => {
      mounted = false;
    };
  }, []);

  const metrics = useMemo(() => {
    const items = availability?.items ?? [];
    const updated = items.filter((item) => item.status === "atualizado").length;
    const attention = items.filter((item) => item.status !== "atualizado").length;
    const totalRows = items.reduce((total, item) => total + item.rows, 0);

    return {
      total: items.length,
      updated,
      attention,
      totalRows
    };
  }, [availability]);

  if (loading) {
    return <LoadingState label="Consultando disponibilidade no banco..." />;
  }

  if (erro) {
    return (
      <div className="glass-panel rounded-3xl p-6">
        <h2 className="text-xl font-bold text-globospot-red">
          Erro ao carregar
        </h2>
        <p className="mt-2 text-globospot-muted">{erro}</p>
      </div>
    );
  }

  const allOk =
    health?.status === "ok" &&
    Boolean(availability) &&
    metrics.total > 0 &&
    metrics.attention === 0;

  return (
    <div className="space-y-6">
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="glass-panel rounded-3xl p-5">
          <div className="flex items-center justify-between gap-4">
            <div>
              <div className="text-sm text-globospot-muted">Status da API</div>
              <div className="mt-2 text-2xl font-black">
                {health?.status === "ok" ? "Online" : "Offline"}
              </div>
              <div className="mt-1 text-xs text-globospot-muted">
                Backend {availability?.backend ?? "—"}
              </div>
            </div>

            <div className="rounded-2xl bg-globospot-blue/15 p-3 text-globospot-blue2">
              <Server className="h-6 w-6" />
            </div>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-5">
          <div className="flex items-center justify-between gap-4">
            <div>
              <div className="text-sm text-globospot-muted">
                Última data encontrada
              </div>
              <div className="mt-2 text-2xl font-black">
                {formatDate(availability?.reference_date)}
              </div>
              <div className="mt-1 text-xs text-globospot-muted">
                Maior data entre as bases
              </div>
            </div>

            <div className="rounded-2xl bg-globospot-purple/15 p-3 text-globospot-purple">
              <CalendarDays className="h-6 w-6" />
            </div>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-5">
          <div className="flex items-center justify-between gap-4">
            <div>
              <div className="text-sm text-globospot-muted">
                Fontes atualizadas
              </div>
              <div className="mt-2 text-2xl font-black">
                {metrics.updated} de {metrics.total}
              </div>
              <div className="mt-1 text-xs text-globospot-muted">
                Comparação feita dentro de cada tipo
              </div>
            </div>

            <div className="rounded-2xl bg-globospot-green/15 p-3 text-globospot-green">
              <CheckCircle2 className="h-6 w-6" />
            </div>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-5">
          <div className="flex items-center justify-between gap-4">
            <div>
              <div className="text-sm text-globospot-muted">
                Fontes com atenção
              </div>
              <div className="mt-2 text-2xl font-black">
                {formatNumber(metrics.attention)}
              </div>
              <div className="mt-1 text-xs text-globospot-muted">
                Defasadas, sem dados ou com erro
              </div>
            </div>

            <div className="rounded-2xl bg-globospot-red/15 p-3 text-globospot-red">
              <TriangleAlert className="h-6 w-6" />
            </div>
          </div>
        </div>
      </section>

      <ChartCard
        title="Atualização das bases GloboSpot"
        subtitle={`Disponibilidade encontrada diretamente no ${
          availability?.backend === "synapse"
            ? `Azure Synapse · schema ${availability.schema_name ?? "std"}`
            : "armazenamento local"
        }.`}
        right={
          <StatusBadge
            ok={allOk}
            label={allOk ? "Bases alinhadas" : "Verificar bases"}
          />
        }
      >
        <div className="mb-4 flex flex-wrap items-center gap-3 text-xs text-globospot-muted">
          <span className="rounded-full border border-white/10 px-3 py-1">
            TVs Únicas: referência interna{" "}
            {formatDate(availability?.reference_dates?.["TVs Únicas"])}
          </span>

          <span className="rounded-full border border-white/10 px-3 py-1">
            TVs Totais: referência interna{" "}
            {formatDate(availability?.reference_dates?.["TVs Totais"])}
          </span>

          <span className="rounded-full border border-white/10 px-3 py-1">
            Grades: referência interna{" "}
            {formatDate(availability?.reference_dates?.["Grade"])}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="table-base min-w-[1100px]">
            <thead>
              <tr>
                <th>Dado</th>
                <th>Praça</th>
                <th>Origem</th>
                <th>Status</th>
                <th>Registros</th>
                <th>Dias</th>
                <th>Primeiro dia</th>
                <th>Último dia</th>
                <th>Cobertura no último dia</th>
              </tr>
            </thead>

            <tbody>
              {(availability?.items ?? []).map((item) => (
                <tr key={`${item.data_type}-${item.praca}`}>
                  <td className="font-semibold">{item.data_type}</td>

                  <td>{shortPraca(item.praca)}</td>

                  <td
                    className="max-w-[300px] truncate text-globospot-muted"
                    title={item.source_tables.join(" + ")}
                  >
                    {item.source_tables.join(" + ") || "—"}
                  </td>

                  <td title={item.error ?? undefined}>
                    <StatusBadge
                      ok={statusOk(item)}
                      label={statusLabel(item)}
                    />
                  </td>

                  <td>{formatNumber(item.rows)}</td>
                  <td>{formatNumber(item.distinct_days)}</td>
                  <td className="text-globospot-muted">
                    {formatDate(item.first_available)}
                  </td>
                  <td className="font-semibold">
                    {formatDate(item.last_available)}
                  </td>
                  <td className="text-globospot-muted">
                    {item.last_day_coverage ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mt-4 flex items-start gap-3 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-globospot-muted">
          <Database className="mt-0.5 h-5 w-5 shrink-0" />

          <p>
            O status compara as quatro praças dentro de cada tipo de dado.
            Uma praça fica como <strong>defasada</strong> quando seu último dia
            é anterior ao maior dia encontrado nas demais praças daquele mesmo
            conjunto. Em TVs Únicas e Grades, a cobertura mostra o primeiro e
            o último horário presentes no dia mais recente.
          </p>
        </div>
      </ChartCard>
    </div>
  );
}
