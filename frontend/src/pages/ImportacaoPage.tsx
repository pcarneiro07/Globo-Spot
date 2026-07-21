// frontend/src/pages/ImportacaoPage.tsx

import { useState } from "react";
import { UploadCloud } from "lucide-react";

import ChartCard from "../components/ChartCard";
import LoadingState from "../components/LoadingState";
import {
  checkDuplicates,
  extractUploadToken,
  importPreview
} from "../services/api";
import type { DuplicateCheckResponse, ImportPreviewResponse } from "../types/globospot";
import { formatNumber } from "../utils/format";

export default function ImportacaoPage() {
  const [kind, setKind] = useState<"spot" | "totais">("spot");
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCheckResponse | null>(null);
  const [uploadToken, setUploadToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function handlePreview() {
    if (files.length === 0) {
      setErro("Selecione pelo menos um CSV.");
      return;
    }

    try {
      setLoading(true);
      setErro(null);
      setDuplicates(null);

      const response = await importPreview(kind, files);
      const token = extractUploadToken(response.message);

      setPreview(response);
      setUploadToken(token);

      if (token) {
        const dup = await checkDuplicates(kind, token);
        setDuplicates(dup);
      }
    } catch (error) {
      setErro(error instanceof Error ? error.message : "Erro na importação.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <ChartCard
        title="Importação"
        subtitle="Preview e checagem de duplicados. Esta tela ainda não executa commit nos mestres."
      >
        <div className="grid gap-4 md:grid-cols-[240px_1fr_auto] md:items-end">
          <label className="space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
              Tipo
            </span>

            <select
              className="input-base"
              value={kind}
              onChange={(event) => {
                setKind(event.target.value as "spot" | "totais");
                setPreview(null);
                setDuplicates(null);
                setUploadToken(null);
              }}
            >
              <option value="spot">TVs Únicas / Spot</option>
              <option value="totais">TVs Totais</option>
            </select>
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
              CSVs
            </span>

            <input
              className="input-base"
              type="file"
              multiple
              accept=".csv,text/csv"
              onChange={(event) => {
                setFiles(Array.from(event.target.files ?? []));
                setPreview(null);
                setDuplicates(null);
                setUploadToken(null);
              }}
            />
          </label>

          <button
            type="button"
            onClick={handlePreview}
            className="inline-flex items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-3 text-sm font-bold text-white shadow-card"
          >
            <UploadCloud className="h-4 w-4" />
            Gerar preview
          </button>
        </div>

        <div className="mt-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-globospot-muted">
          Segurança: esta tela faz apenas <strong className="text-white">preview</strong> e{" "}
          <strong className="text-white">checagem de duplicados</strong>. O commit fica bloqueado
          nesta primeira versão do front.
        </div>
      </ChartCard>

      {erro && (
        <div className="rounded-3xl border border-globospot-red/25 bg-globospot-red/10 p-4 text-globospot-red">
          {erro}
        </div>
      )}

      {loading && <LoadingState label="Processando arquivo..." />}

      {preview && (
        <section className="grid gap-4 md:grid-cols-4">
          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Linhas padronizadas</div>
            <div className="mt-2 text-3xl font-black">
              {formatNumber(preview.summary.standardized_rows)}
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Praças detectadas</div>
            <div className="mt-2 text-3xl font-black">
              {preview.summary.pracas_detectadas.length}
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Duplicados</div>
            <div className="mt-2 text-3xl font-black">
              {formatNumber(duplicates?.duplicated_rows)}
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Novas linhas</div>
            <div className="mt-2 text-3xl font-black">
              {formatNumber(duplicates?.new_rows)}
            </div>
          </div>
        </section>
      )}

      {uploadToken && (
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-4 text-sm text-globospot-muted">
          Upload token temporário: <span className="font-mono text-white">{uploadToken}</span>
        </div>
      )}

      {duplicates && (
        <ChartCard title="Checagem de duplicados" subtitle="Resumo por praça.">
          <div className="grid gap-3 md:grid-cols-4">
            {Object.entries(duplicates.duplicated_by_praca).map(([praca, value]) => (
              <div key={praca} className="rounded-2xl bg-white/[0.035] p-4">
                <div className="text-sm text-globospot-muted">{praca.replace("Eptv ", "")}</div>
                <div className="mt-2 text-2xl font-black">{formatNumber(value)}</div>
              </div>
            ))}
          </div>
        </ChartCard>
      )}

      {preview && (
        <ChartCard title="Preview do arquivo" subtitle="Amostra das primeiras linhas padronizadas.">
          <div className="max-h-[520px] overflow-auto">
            <table className="table-base">
              <thead className="sticky top-0 bg-globospot-panel">
                <tr>
                  {Object.keys(preview.preview[0] ?? {}).map((col) => (
                    <th key={col}>{col}</th>
                  ))}
                </tr>
              </thead>

              <tbody>
                {preview.preview.map((row, idx) => (
                  <tr key={idx}>
                    {Object.keys(preview.preview[0] ?? {}).map((col) => (
                      <td key={col}>{String(row[col] ?? "—")}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      )}
    </div>
  );
}