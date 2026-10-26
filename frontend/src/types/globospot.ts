// frontend/src/types/globospot.ts

export type PracaName =
  | "Eptv Campinas"
  | "Eptv Central"
  | "Eptv Ribeirao"
  | "Eptv Sul De Minas";

export interface BaseResponse {
  success: boolean;
  message?: string | null;
}

export interface UnicasFilters {
  ref_start: string;
  ref_end: string;
  comp_start: string;
  comp_end: string;
  dow_idx: number[];
  min_start: number;
  min_end: number;
}

export interface KpiComparison {
  ref_value: number | null;
  comp_value: number | null;
  delta_abs: number | null;
  delta_pct: number | null;
}

export interface TimeSeriesPoint {
  minute: number;
  label: string;
  ref_value: number | null;
  comp_value: number | null;
}

export interface MasterFileStatus {
  praca: PracaName;
  file_name: string;
  file_path: string;
  exists: boolean;
  rows: number;
  first_available: string | null;
  last_available: string | null;
  size_bytes: number | null;
}

export interface MastersStatusResponse extends BaseResponse {
  data_dir: string;
  spot: MasterFileStatus[];
  totais: MasterFileStatus[];
}

export type DataAvailabilityStatus =
  | "atualizado"
  | "defasado"
  | "sem_dados"
  | "erro";

export type DataAvailabilityType = "TVs Únicas" | "TVs Totais" | "Grade";

export interface DataAvailabilityItem {
  data_type: DataAvailabilityType;
  praca: PracaName;
  source_tables: string[];
  rows: number;
  distinct_days: number;
  first_available: string | null;
  last_available: string | null;
  last_day_start_min: number | null;
  last_day_end_min: number | null;
  last_day_coverage: string | null;
  days_lag: number | null;
  status: DataAvailabilityStatus;
  error?: string | null;
}

export interface DataAvailabilityResponse extends BaseResponse {
  backend: "synapse" | "csv";
  schema_name: string | null;
  reference_date: string | null;
  reference_dates: Record<string, string | null>;
  items: DataAvailabilityItem[];
}

export interface PracasResponse extends BaseResponse {
  pracas: PracaName[];
}

export interface UnicasComparisonRequest {
  praca: PracaName;
  filters: UnicasFilters;
}

export interface UnicasComparisonResponse extends BaseResponse {
  praca: PracaName;
  filters: UnicasFilters;
  kpi: KpiComparison;
  curve: TimeSeriesPoint[];
}

export type FaixasHorariasAggregation = "diario" | "semanal" | "mensal";

export interface FaixasHorariasPoint {
  index: number;
  label: string;
  ref_label?: string | null;
  comp_label?: string | null;
  ref_start?: string | null;
  ref_end?: string | null;
  comp_start?: string | null;
  comp_end?: string | null;
  ref_value?: number | null;
  comp_value?: number | null;
}

export interface FaixasHorariasKpi {
  ref_mean?: number | null;
  comp_mean?: number | null;
  ref_days: number;
  comp_days: number;
}

export interface FaixasHorariasResponse extends BaseResponse {
  praca: PracaName;
  filters: UnicasFilters;
  aggregation: FaixasHorariasAggregation;
  kpi: FaixasHorariasKpi;
  series: FaixasHorariasPoint[];
}

export interface MonthlySeriesPoint {
  month: number;
  month_label: string;
  current_value: number | null;
  previous_value: number | null;
}

export interface TotaisMensalResponse extends BaseResponse {
  praca: PracaName;
  year_cur: number;
  year_prev: number;
  kpi: KpiComparison;
  series: MonthlySeriesPoint[];
}

export interface WeeklySeriesPoint {
  week: number;
  week_label: string;
  current_value: number | null;
  previous_value: number | null;
  is_selected: boolean;
  is_16qam_event: boolean;
}

export interface TotaisSemanalResponse extends BaseResponse {
  praca: PracaName;
  year_cur: number;
  year_prev: number;
  week_ref: number;
  comparison_mode: string;
  kpi: KpiComparison;
  series: WeeklySeriesPoint[];
}

export interface ProgramWindow {
  programa: string;
  start_min: number;
  end_min: number;
  start_label: string;
  end_label: string;
  color?: string | null;
}

export interface ProgramCard {
  programa: string;
  start_min: number;
  end_min: number;
  label: string;
  ref_value: number | null;
  comp_value: number | null;
  delta_abs: number | null;
  delta_pct: number | null;
  qtd_dias_ref: number;
  qtd_dias_comp: number;
}

export interface ProgramasRequest {
  praca: PracaName;
  filters: UnicasFilters;
  programas: string[];
}

export interface ProgramasAvailableResponse extends BaseResponse {
  praca: PracaName;
  filters: UnicasFilters;
  programas: string[];
}

export interface ProgramasAnalysisResponse extends BaseResponse {
  praca: PracaName;
  filters: UnicasFilters;
  kpi_praca: KpiComparison;
  curve: TimeSeriesPoint[];
  selected_windows: ProgramWindow[];
  cards: ProgramCard[];
}

export interface DiarioProgramRow {
  programa: string;
  hora_inicio: string;
  hora_fim: string;
  start_min: number;
  end_min: number;
  ref_value: number | null;
  comp_value: number | null;
  delta_abs: number | null;
  delta_pct: number | null;
  qtd_dias_ref: number;
  qtd_dias_comp: number;
}

export interface DiarioDaypartRow {
  faixa: string;
  intervalo: string;
  start_min: number;
  end_min: number;
  ref_value: number | null;
  comp_value: number | null;
  delta_abs: number | null;
  delta_pct: number | null;
}

export interface DiarioProgramChart {
  programa: string;

  hora_inicio: string;
  hora_fim: string;
  start_min: number;
  end_min: number;

  chart_start_min: number;
  chart_end_min: number;
  chart_start_label: string;
  chart_end_label: string;

  color: string | null;

  ref_value: number | null;
  comp_value: number | null;
  delta_abs: number | null;
  delta_pct: number | null;

  qtd_dias_ref: number;
  qtd_dias_comp: number;

  curve: TimeSeriesPoint[];
}

export interface DiarioResponse extends BaseResponse {
  praca: PracaName;
  filters: UnicasFilters;
  programas: DiarioProgramRow[];
  faixas_horarias: DiarioDaypartRow[];
  program_charts: DiarioProgramChart[];
}

export interface ImportUploadSummary {
  kind: "spot" | "totais";
  total_rows: number;
  standardized_rows: number;
  valid_rows: number;
  rejected_rows: number;
  rejection_reasons: Record<string, number>;
  source_files: string[];
  pracas_detectadas: PracaName[];
  first_available: string | null;
  last_available: string | null;
}

export interface ImportRejectedRow {
  source_file: string;
  row_number: number;
  reason: string;
  data: Record<string, string | number | null>;
}

export interface ImportPreviewResponse extends BaseResponse {
  summary: ImportUploadSummary;
  preview: Record<string, string | number | null>[];
  rejected_preview: ImportRejectedRow[];
  upload_token: string | null;
}

export interface DuplicateCheckResponse extends BaseResponse {
  kind: "spot" | "totais";
  total_rows: number;
  duplicated_rows: number;
  new_rows: number;
  internal_duplicated_rows: number;
  master_duplicated_rows: number;
  conflicting_keys: number;
  duplicated_by_praca: Record<string, number>;
  duplicate_keys_by_praca: Record<string, string[]>;
  sample: {
    praca: PracaName;
    key: string;
    old: number | null;
    new: number | null;
    conflict_type: "internal" | "master";
    source_file: string | null;
    row_number: number | null;
  }[];
}

export interface ImportCommitResponse extends BaseResponse {
  kind: "spot" | "totais";
  replaced_duplicates: boolean;
  operation_id: string | null;
  inserted_rows: number;
  replaced_rows: number;
  rejected_rows: number;
  rolled_back: boolean;
  results: {
    praca: PracaName;
    linhas_upload_na_praca: number;
    linhas_concat_before_dedup: number;
    linhas_final_written: number;
    linhas_inseridas: number;
    linhas_substituidas: number;
  }[];
}

export interface HealthResponse {
  status: "ok";
  app_name: string;
  version: string;
  data_dir: string;
}

// ============================================================
// COMPARAÇÃO PRAÇA CADERNO — SPOT × INSTAR
// ============================================================

export interface CadernoFilters {
  ref_start: string;
  ref_end: string;
  comp_start: string;
  comp_end: string;
  dow_idx: number[];
  min_start: number;
  min_end: number;
}

export interface PracaCadernoAvailabilityItem {
  caderno: string;
  praca: PracaName;
  files: string[];
  rows: number;
  distinct_days: number;
  first_available: string | null;
  last_available: string | null;
  interval_minutes: number;
  first_minute: number | null;
  last_minute: number | null;
}

export interface PracaCadernoAvailabilityResponse extends BaseResponse {
  items: PracaCadernoAvailabilityItem[];
}

export interface CadernoNormalizationBases {
  method: string;
  spot_base: number | null;
  instar_base: number | null;
}

export interface CadernoCorrelation {
  pearson: number | null;
  spearman: number | null;
  aligned_blocks: number;
}

export interface PracaCadernoCurvePoint {
  minute: number;
  label: string;

  spot_ref: number | null;
  instar_ref: number | null;
  spot_comp: number | null;
  instar_comp: number | null;

  spot_ref_index: number | null;
  instar_ref_index: number | null;
  spot_comp_index: number | null;
  instar_comp_index: number | null;
}

export interface PracaCadernoBlockPoint {
  start_min: number;
  end_min: number;
  label: string;

  spot_ref: number | null;
  instar_ref: number | null;
  spot_comp: number | null;
  instar_comp: number | null;

  spot_ref_index: number | null;
  instar_ref_index: number | null;
  spot_comp_index: number | null;
  instar_comp_index: number | null;
}

export interface PracaCadernoComparisonResponse extends BaseResponse {
  caderno: string;
  praca: PracaName;
  filters: CadernoFilters;
  source_files: string[];

  spot_days_ref: number;
  spot_days_comp: number;
  instar_days_ref: number;
  instar_days_comp: number;

  normalization: CadernoNormalizationBases;
  correlation_ref: CadernoCorrelation;
  correlation_comp: CadernoCorrelation;

  curve: PracaCadernoCurvePoint[];
  blocks: PracaCadernoBlockPoint[];
}
