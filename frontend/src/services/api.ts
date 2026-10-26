// frontend/src/services/api.ts

import axios from "axios";

import type {
  DataAvailabilityResponse,
  DiarioResponse,
  DuplicateCheckResponse,
  FaixasHorariasAggregation,
  FaixasHorariasResponse,
  HealthResponse,
  ImportCommitResponse,
  ImportPreviewResponse,
  MastersStatusResponse,
  PracasResponse,
  PracaName,
  CadernoFilters,
  PracaCadernoAvailabilityResponse,
  PracaCadernoComparisonResponse,
  ProgramasAnalysisResponse,
  ProgramasAvailableResponse,
  TotaisMensalResponse,
  TotaisSemanalResponse,
  UnicasComparisonResponse,
  UnicasFilters
} from "../types/globospot";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 180000
});

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
  }
  return error instanceof Error ? error.message : fallback;
}

export const DEFAULT_FILTERS: UnicasFilters = {
  ref_start: "2026-04-06",
  ref_end: "2026-04-12",
  comp_start: "2026-03-30",
  comp_end: "2026-04-05",
  dow_idx: [0, 1, 2, 3, 4, 5, 6],
  min_start: 360,
  min_end: 1439
};

export const DEFAULT_PRACA: PracaName = "Eptv Campinas";

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>("/api/health");
  return data;
}

export async function getMastersStatus(): Promise<MastersStatusResponse> {
  const { data } = await api.get<MastersStatusResponse>("/api/status/masters");
  return data;
}

export async function getDataAvailability(): Promise<DataAvailabilityResponse> {
  const { data } = await api.get<DataAvailabilityResponse>(
    "/api/status/data-availability"
  );
  return data;
}

export async function getPracas(): Promise<PracasResponse> {
  const { data } = await api.get<PracasResponse>("/api/pracas");
  return data;
}

export async function getUnicasComparison(
  praca: PracaName,
  filters: UnicasFilters
): Promise<UnicasComparisonResponse> {
  const { data } = await api.post<UnicasComparisonResponse>("/api/unicas/comparacao", {
    praca,
    filters
  });

  return data;
}

export async function getFaixasHorariasEvolucao(
  praca: PracaName,
  filters: UnicasFilters,
  aggregation: FaixasHorariasAggregation
): Promise<FaixasHorariasResponse> {
  const { data } = await api.post<FaixasHorariasResponse>(
    "/api/faixas-horarias/evolucao",
    {
      praca,
      filters,
      aggregation
    }
  );

  return data;
}

export async function getTotaisMensal(
  praca: PracaName,
  yearCur: number,
  yearPrev: number
): Promise<TotaisMensalResponse> {
  const { data } = await api.post<TotaisMensalResponse>("/api/totais/mensal", {
    praca,
    year_cur: yearCur,
    year_prev: yearPrev
  });

  return data;
}

export async function getTotaisSemanal(
  praca: PracaName,
  yearCur: number,
  weekRef: number,
  comparisonMode: "mesma_semana_ano_anterior" | "semana_anterior"
): Promise<TotaisSemanalResponse> {
  const { data } = await api.post<TotaisSemanalResponse>("/api/totais/semanal", {
    praca,
    year_cur: yearCur,
    week_ref: weekRef,
    comparison_mode: comparisonMode
  });

  return data;
}

export async function getProgramasDisponiveis(
  praca: PracaName,
  filters: UnicasFilters
): Promise<ProgramasAvailableResponse> {
  const { data } = await api.post<ProgramasAvailableResponse>("/api/programas/disponiveis", {
    praca,
    filters,
    programas: []
  });

  return data;
}

export async function getProgramasAnalise(
  praca: PracaName,
  filters: UnicasFilters,
  programas: string[]
): Promise<ProgramasAnalysisResponse> {
  const { data } = await api.post<ProgramasAnalysisResponse>("/api/programas/analise", {
    praca,
    filters,
    programas
  });

  return data;
}

export async function getDiario(
  praca: PracaName,
  filters: UnicasFilters
): Promise<DiarioResponse> {
  const { data } = await api.post<DiarioResponse>("/api/diario", {
    praca,
    filters
  });

  return data;
}

export async function importPreview(
  kind: "spot" | "totais",
  files: File[]
): Promise<ImportPreviewResponse> {
  const form = new FormData();
  form.append("kind", kind);

  files.forEach((file) => {
    form.append("files", file);
  });

  const { data } = await api.post<ImportPreviewResponse>("/api/importacao/preview", form, {
    headers: {
      "Content-Type": "multipart/form-data"
    }
  });

  return data;
}

export async function checkDuplicates(
  kind: "spot" | "totais",
  uploadToken: string
): Promise<DuplicateCheckResponse> {
  const form = new FormData();
  form.append("kind", kind);
  form.append("upload_token", uploadToken);

  const { data } = await api.post<DuplicateCheckResponse>(
    "/api/importacao/check-duplicates",
    form
  );

  return data;
}

export async function commitImport(
  kind: "spot" | "totais",
  uploadToken: string,
  allowReplace: boolean
): Promise<ImportCommitResponse> {
  const form = new FormData();
  form.append("kind", kind);
  form.append("upload_token", uploadToken);
  form.append("allow_replace", String(allowReplace));

  const { data } = await api.post<ImportCommitResponse>("/api/importacao/commit", form);
  return data;
}

export function extractUploadToken(message?: string | null): string | null {
  if (!message || !message.includes("upload_token=")) return null;
  return message.split("upload_token=", 2)[1]?.trim() || null;
}

export async function getPracaCadernoAvailability(): Promise<PracaCadernoAvailabilityResponse> {
  const { data } = await api.get<PracaCadernoAvailabilityResponse>(
    "/api/praca-caderno/disponibilidade"
  );

  return data;
}

export async function getPracaCadernoComparison(
  caderno: string,
  praca: PracaName,
  filters: CadernoFilters
): Promise<PracaCadernoComparisonResponse> {
  const { data } = await api.post<PracaCadernoComparisonResponse>(
    "/api/praca-caderno/comparacao",
    {
      caderno,
      praca,
      filters
    }
  );

  return data;
}
