import { useState } from "react";
import { UploadCloud } from "lucide-react";

import ChartCard from "../components/ChartCard";
import LoadingState from "../components/LoadingState";
import {
  checkDuplicates,
  commitImport,
  extractUploadToken,
  getApiErrorMessage,
  importPreview
} from "../services/api";
import type {
  DuplicateCheckResponse,
  ImportCommitResponse,
  ImportPreviewResponse
} from "../types/globospot";
import { formatNumber } from "../utils/format";

export default function ImportacaoPage() {
  const [kind, setKind] = useState<"spot" | "totais">("spot");
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCheckResponse | null>(null);
  const [commitResult, setCommitResult] = useState<ImportCommitResponse | null>(null);
  const [uploadToken, setUploadToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  function resetResult() {
    setPreview(null);
    setDuplicates(null);
    setCommitResult(null);
    setUploadToken(null);
    setErro(null);
  }

  async function handlePreview() {
    if (files.length === 0) {
      setErro("Selecione pelo menos um CSV.");
      return;
    }

    try {
      setLoading(true);
      setErro(null);
      setDuplicates(null);
      setCommitResult(null);

      const response = await importPreview(kind, files);
      const token = response.upload_token ?? extractUploadToken(response.message);

      setPreview(response);
      setUploadToken(token);

      if (token) {
        const duplicateResponse = await checkDuplicates(kind, token);
        setDuplicates(duplicateResponse);
      }
    } catch (error) {
      setErro(getApiErrorMessage(error, "Erro na importação."));
    } finally {
      setLoading(false);
    }
  }

  async function handleCommit() {
    if (!uploadToken || !duplicates) return;

    let allowReplace = false;
    if (duplicates.duplicated_rows > 0) {
      allowReplace = window.confirm(
        `Foram encontrados ${formatNumber(duplicates.duplicated_rows)} conflitos. ` +
          "Deseja substituir os registros existentes pelos valores novos?"
      );
      if (!allowReplace) return;
    }

    try {
      setLoading(true);
      setErro(null);
      setCommitResult(null);
      const response = await commitImport(kind, uploadToken, allowReplace);
      setCommitResult(response);
      if (!response.success) {
        setErro(response.message || "A importação não foi concluída.");
        return;
      }
      setUploadToken(null);
    } catch (error) {
      setErro(getApiErrorMessage(error, "Erro ao confirmar a importação."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <ChartCard
        title="Importação"
        subtitle="Preview, validação, checagem de duplicados e atualização segura dos mestres."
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
                resetResult();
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
                resetResult();
              }}
            />
          </label>

          <button
            type="button"
            onClick={handlePreview}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-3 text-sm font-bold text-white shadow-card disabled:cursor-not-allowed disabled:opacity-60"
          >
            <UploadCloud className="h-4 w-4" />
            Gerar preview
          </button>
        </div>

        <div className="mt-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-globospot-muted">
          Segurança: o commit cria backup, grava de forma atômica e bloqueia conflitos sem
          confirmação de substituição.
        </div>

        {uploadToken && duplicates && (
          <div className="mt-4 flex justify-end">
            <button
              type="button"
              onClick={handleCommit}
              disabled={loading || (preview?.summary.valid_rows ?? 0) === 0}
              className="inline-flex items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-globospot-blue to-globospot-blue2 px-5 py-3 text-sm font-bold text-white shadow-card disabled:cursor-not-allowed disabled:opacity-60"
            >
              <UploadCloud className="h-4 w-4" />
              Confirmar importação
            </button>
          </div>
        )}
      </ChartCard>

      {erro && (
        <div className="rounded-3xl border border-globospot-red/25 bg-globospot-red/10 p-4 text-globospot-red">
          {erro}
        </div>
      )}

      {commitResult?.success && (
        <div className="rounded-3xl border border-globospot-green/25 bg-globospot-green/10 p-4 text-globospot-green">
          {commitResult.message} Inseridas: {formatNumber(commitResult.inserted_rows)} ·
          Substituídas: {formatNumber(commitResult.replaced_rows)} · Operação: {commitResult.operation_id}
        </div>
      )}

      {loading && <LoadingState label="Processando arquivo..." />}

      {preview && (
        <section className="grid gap-4 md:grid-cols-4">
          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Linhas válidas</div>
            <div className="mt-2 text-3xl font-black">
              {formatNumber(preview.summary.valid_rows)}
            </div>
          </div>

          <div className="glass-panel rounded-3xl p-5">
            <div className="text-sm text-globospot-muted">Linhas rejeitadas</div>
            <div className="mt-2 text-3xl font-black">
              {formatNumber(preview.summary.rejected_rows)}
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

          {duplicates.sample.length > 0 && (
            <div className="mt-4 max-h-[360px] overflow-auto">
              <table className="table-base">
                <thead className="sticky top-0 bg-globospot-panel">
                  <tr>
                    <th>Praça</th>
                    <th>Chave</th>
                    <th>Tipo</th>
                    <th>Valor anterior</th>
                    <th>Valor novo</th>
                  </tr>
                </thead>
                <tbody>
                  {duplicates.sample.map((row, index) => (
                    <tr key={`${row.praca}-${row.key}-${row.conflict_type}-${index}`}>
                      <td>{row.praca.replace("Eptv ", "")}</td>
                      <td>{row.key}</td>
                      <td>{row.conflict_type === "master" ? "Mestre" : "No upload"}</td>
                      <td>{formatNumber(row.old)}</td>
                      <td>{formatNumber(row.new)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ChartCard>
      )}

      {preview && preview.rejected_preview.length > 0 && (
        <ChartCard title="Linhas rejeitadas" subtitle="Amostra com o motivo de cada rejeição.">
          <div className="max-h-[360px] overflow-auto">
            <table className="table-base">
              <thead className="sticky top-0 bg-globospot-panel">
                <tr>
                  <th>Arquivo</th>
                  <th>Linha</th>
                  <th>Motivo</th>
                </tr>
              </thead>
              <tbody>
                {preview.rejected_preview.map((row, index) => (
                  <tr key={`${row.source_file}-${row.row_number}-${index}`}>
                    <td>{row.source_file}</td>
                    <td>{row.row_number}</td>
                    <td>{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      )}

      {preview && (
        <ChartCard title="Preview do arquivo" subtitle="Amostra das primeiras linhas padronizadas.">
          <div className="max-h-[520px] overflow-auto">
            <table className="table-base">
              <thead className="sticky top-0 bg-globospot-panel">
                <tr>
                  {Object.keys(preview.preview[0] ?? {}).map((column) => (
                    <th key={column}>{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.preview.map((row, index) => (
                  <tr key={index}>
                    {Object.keys(preview.preview[0] ?? {}).map((column) => (
                      <td key={column}>{String(row[column] ?? "—")}</td>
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
