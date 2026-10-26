# backend/app/core/schemas.py

from datetime import date, datetime
from enum import Enum
from typing import Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.constants import PRACAS_FIXAS


# ============================================================
# TIPOS BÁSICOS
# ============================================================

PracaName = Literal[
    "Eptv Campinas",
    "Eptv Central",
    "Eptv Ribeirao",
    "Eptv Sul De Minas",
]


class BaseResponse(BaseModel):
    success: bool = True
    message: Optional[str] = None


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    detail: Optional[str] = None


# ============================================================
# FILTROS GLOBAIS
# ============================================================

class UnicasFilters(BaseModel):
    """
    Filtros globais equivalentes à sidebar atual do Streamlit.

    Usado por:
    - TVs Únicas
    - Análise de Programas
    - Diário
    """

    ref_start: date
    ref_end: date
    comp_start: date
    comp_end: date

    # 0=Seg, 1=Ter, ..., 6=Dom
    dow_idx: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])

    # minutos desde 00:00
    min_start: int = Field(default=6 * 60, ge=0, le=1439)
    min_end: int = Field(default=23 * 60 + 59, ge=0, le=1439)

    @field_validator("dow_idx")
    @classmethod
    def validate_dow_idx(cls, v: List[int]) -> List[int]:
        if not v:
            return []

        clean = sorted(set(int(x) for x in v))

        invalid = [x for x in clean if x < 0 or x > 6]
        if invalid:
            raise ValueError(f"Dia da semana inválido: {invalid}. Use 0=Seg até 6=Dom.")

        return clean

    @model_validator(mode="after")
    def validate_periods(self):
        if self.ref_end < self.ref_start:
            raise ValueError("ref_end não pode ser menor que ref_start.")

        if self.comp_end < self.comp_start:
            raise ValueError("comp_end não pode ser menor que comp_start.")

        if self.min_end < self.min_start:
            raise ValueError("min_end não pode ser menor que min_start.")

        return self


class TimeRangeLabel(BaseModel):
    start_min: int
    end_min: int
    label: str


# ============================================================
# STATUS / MESTRES
# ============================================================

class MasterFileStatus(BaseModel):
    praca: PracaName
    file_name: str
    file_path: str
    exists: bool
    rows: int = 0
    first_available: Optional[Union[date, datetime]] = None
    last_available: Optional[Union[date, datetime]] = None
    size_bytes: Optional[int] = None


class MastersStatusResponse(BaseResponse):
    data_dir: str
    spot: List[MasterFileStatus]
    totais: List[MasterFileStatus]


class DataAvailabilityItem(BaseModel):
    data_type: Literal["TVs Únicas", "TVs Totais", "Grade"]
    praca: PracaName
    source_tables: List[str] = Field(default_factory=list)
    rows: int = 0
    distinct_days: int = 0
    first_available: Optional[date] = None
    last_available: Optional[date] = None
    last_day_start_min: Optional[int] = None
    last_day_end_min: Optional[int] = None
    last_day_coverage: Optional[str] = None
    days_lag: Optional[int] = None
    status: Literal["atualizado", "defasado", "sem_dados", "erro"] = "sem_dados"
    error: Optional[str] = None


class DataAvailabilityResponse(BaseResponse):
    backend: Literal["synapse", "csv"]
    schema_name: Optional[str] = None
    reference_date: Optional[date] = None
    reference_dates: Dict[str, Optional[date]] = Field(default_factory=dict)
    items: List[DataAvailabilityItem] = Field(default_factory=list)


class PracasResponse(BaseResponse):
    pracas: List[PracaName]


# ============================================================
# KPIs / GRÁFICOS
# ============================================================

class KpiComparison(BaseModel):
    ref_value: Optional[float] = None
    comp_value: Optional[float] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None


class ChartPoint(BaseModel):
    x: Union[str, int, float]
    y: Optional[float] = None


class TimeSeriesPoint(BaseModel):
    minute: int
    label: str
    ref_value: Optional[float] = None
    comp_value: Optional[float] = None


class ComparisonCurveResponse(BaseResponse):
    praca: PracaName
    filters: UnicasFilters
    kpi: KpiComparison
    curve: List[TimeSeriesPoint]


# ============================================================
# TVs ÚNICAS
# ============================================================

class UnicasComparisonRequest(BaseModel):
    praca: PracaName
    filters: UnicasFilters


class UnicasComparisonResponse(ComparisonCurveResponse):
    pass


# ============================================================
# FAIXAS HORARIAS
# ============================================================

FaixasHorariasAggregation = Literal["diario", "semanal", "mensal"]


class FaixasHorariasRequest(BaseModel):
    praca: PracaName
    filters: UnicasFilters
    aggregation: FaixasHorariasAggregation = "diario"


class FaixasHorariasPoint(BaseModel):
    index: int
    label: str

    ref_label: Optional[str] = None
    comp_label: Optional[str] = None

    ref_start: Optional[date] = None
    ref_end: Optional[date] = None
    comp_start: Optional[date] = None
    comp_end: Optional[date] = None

    ref_value: Optional[float] = None
    comp_value: Optional[float] = None


class FaixasHorariasKpi(BaseModel):
    ref_mean: Optional[float] = None
    comp_mean: Optional[float] = None
    ref_days: int = 0
    comp_days: int = 0


class FaixasHorariasResponse(BaseResponse):
    praca: PracaName
    filters: UnicasFilters
    aggregation: FaixasHorariasAggregation
    kpi: FaixasHorariasKpi
    series: List[FaixasHorariasPoint] = Field(default_factory=list)


# ============================================================
# TVs TOTAIS
# ============================================================

class TotaisMensalRequest(BaseModel):
    praca: PracaName
    year_cur: Optional[int] = None
    year_prev: Optional[int] = None


class MonthlySeriesPoint(BaseModel):
    month: int
    month_label: str
    current_value: Optional[float] = None
    previous_value: Optional[float] = None


class TotaisMensalResponse(BaseResponse):
    praca: PracaName
    year_cur: int
    year_prev: int
    kpi: KpiComparison
    series: List[MonthlySeriesPoint]


class TotaisSemanalRequest(BaseModel):
    praca: PracaName
    year_cur: Optional[int] = None
    week_ref: Optional[int] = None
    comparison_mode: Literal[
        "mesma_semana_ano_anterior",
        "semana_anterior",
    ] = "mesma_semana_ano_anterior"


class WeeklySeriesPoint(BaseModel):
    week: int
    week_label: str
    current_value: Optional[float] = None
    previous_value: Optional[float] = None
    is_selected: bool = False
    is_16qam_event: bool = False


class TotaisSemanalResponse(BaseResponse):
    praca: PracaName
    year_cur: int
    year_prev: int
    week_ref: int
    comparison_mode: str
    kpi: KpiComparison
    series: List[WeeklySeriesPoint]


# ============================================================
# GRADES / PROGRAMAS
# ============================================================

class ProgramWindow(BaseModel):
    programa: str
    start_min: int
    end_min: int
    start_label: str
    end_label: str
    color: Optional[str] = None


class ProgramOccurrence(BaseModel):
    date: date
    start_min: int
    end_min: int
    start_label: str
    end_label: str


class ProgramCard(BaseModel):
    programa: str
    start_min: int
    end_min: int
    label: str
    ref_value: Optional[float] = None
    comp_value: Optional[float] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None
    qtd_dias_ref: int = 0
    qtd_dias_comp: int = 0


class ProgramasRequest(BaseModel):
    praca: PracaName
    filters: UnicasFilters
    programas: List[str] = Field(default_factory=list)


class ProgramasAvailableResponse(BaseResponse):
    praca: PracaName
    filters: UnicasFilters
    programas: List[str]


class ProgramasAnalysisResponse(BaseResponse):
    praca: PracaName
    filters: UnicasFilters
    kpi_praca: KpiComparison
    curve: List[TimeSeriesPoint]
    selected_windows: List[ProgramWindow]
    cards: List[ProgramCard]


# ============================================================
# COMPARAÇÃO PRAÇA CADERNO — SPOT × INSTAR
# ============================================================

class CadernoFilters(BaseModel):
    """
    Filtros por dia de caderno Instar.

    O eixo de horário aceita 06:00 até 29:59. Horas acima de 24h
    pertencem ao dia civil seguinte, mas continuam associadas à data
    original do caderno.
    """

    ref_start: date
    ref_end: date
    comp_start: date
    comp_end: date

    # 0=Seg, 1=Ter, ..., 6=Dom, aplicado à data do caderno.
    dow_idx: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])

    # minutos desde 00:00 do dia de caderno. 29:45 = 1785.
    min_start: int = Field(default=6 * 60, ge=0, le=1799)
    min_end: int = Field(default=29 * 60 + 45, ge=0, le=1799)

    @field_validator("dow_idx")
    @classmethod
    def validate_caderno_dow_idx(cls, v: List[int]) -> List[int]:
        if not v:
            return []

        clean = sorted(set(int(x) for x in v))
        invalid = [x for x in clean if x < 0 or x > 6]

        if invalid:
            raise ValueError(f"Dia da semana inválido: {invalid}. Use 0=Seg até 6=Dom.")

        return clean

    @model_validator(mode="after")
    def validate_caderno_periods(self):
        if self.ref_end < self.ref_start:
            raise ValueError("ref_end não pode ser menor que ref_start.")

        if self.comp_end < self.comp_start:
            raise ValueError("comp_end não pode ser menor que comp_start.")

        if self.min_end < self.min_start:
            raise ValueError("min_end não pode ser menor que min_start.")

        return self


class PracaCadernoAvailabilityItem(BaseModel):
    caderno: str
    praca: PracaName
    files: List[str] = Field(default_factory=list)
    rows: int = 0
    distinct_days: int = 0
    first_available: Optional[date] = None
    last_available: Optional[date] = None
    interval_minutes: int = 15
    first_minute: Optional[int] = None
    last_minute: Optional[int] = None


class PracaCadernoAvailabilityResponse(BaseResponse):
    items: List[PracaCadernoAvailabilityItem] = Field(default_factory=list)


class PracaCadernoComparisonRequest(BaseModel):
    caderno: str
    praca: PracaName
    filters: CadernoFilters


class CadernoNormalizationBases(BaseModel):
    method: str = "indice_base_100_media_combinada"
    spot_base: Optional[float] = None
    instar_base: Optional[float] = None


class CadernoCorrelation(BaseModel):
    pearson: Optional[float] = None
    spearman: Optional[float] = None
    aligned_blocks: int = 0


class PracaCadernoCurvePoint(BaseModel):
    minute: int
    label: str

    spot_ref: Optional[float] = None
    instar_ref: Optional[float] = None
    spot_comp: Optional[float] = None
    instar_comp: Optional[float] = None

    spot_ref_index: Optional[float] = None
    instar_ref_index: Optional[float] = None
    spot_comp_index: Optional[float] = None
    instar_comp_index: Optional[float] = None


class PracaCadernoBlockPoint(BaseModel):
    start_min: int
    end_min: int
    label: str

    spot_ref: Optional[float] = None
    instar_ref: Optional[float] = None
    spot_comp: Optional[float] = None
    instar_comp: Optional[float] = None

    spot_ref_index: Optional[float] = None
    instar_ref_index: Optional[float] = None
    spot_comp_index: Optional[float] = None
    instar_comp_index: Optional[float] = None


class PracaCadernoComparisonResponse(BaseResponse):
    caderno: str
    praca: PracaName
    filters: CadernoFilters
    source_files: List[str] = Field(default_factory=list)

    spot_days_ref: int = 0
    spot_days_comp: int = 0
    instar_days_ref: int = 0
    instar_days_comp: int = 0

    normalization: CadernoNormalizationBases
    correlation_ref: CadernoCorrelation
    correlation_comp: CadernoCorrelation

    curve: List[PracaCadernoCurvePoint] = Field(default_factory=list)
    blocks: List[PracaCadernoBlockPoint] = Field(default_factory=list)


# ============================================================
# DIÁRIO
# ============================================================

class DiarioRequest(BaseModel):
    praca: PracaName
    filters: UnicasFilters


class DiarioProgramRow(BaseModel):
    programa: str
    hora_inicio: str
    hora_fim: str
    start_min: int
    end_min: int
    ref_value: Optional[float] = None
    comp_value: Optional[float] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None
    qtd_dias_ref: int = 0
    qtd_dias_comp: int = 0


class DiarioDaypartRow(BaseModel):
    faixa: str
    intervalo: str
    start_min: int
    end_min: int
    ref_value: Optional[float] = None
    comp_value: Optional[float] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None


class DiarioProgramChart(BaseModel):
    programa: str

    # Janela média do programa na grade de referência.
    hora_inicio: str
    hora_fim: str
    start_min: int
    end_min: int

    # Janela automática do gráfico: 15 minutos antes e depois.
    chart_start_min: int
    chart_end_min: int
    chart_start_label: str
    chart_end_label: str

    color: Optional[str] = None

    ref_value: Optional[float] = None
    comp_value: Optional[float] = None
    delta_abs: Optional[float] = None
    delta_pct: Optional[float] = None

    qtd_dias_ref: int = 0
    qtd_dias_comp: int = 0

    curve: List[TimeSeriesPoint] = Field(default_factory=list)


class DiarioResponse(BaseResponse):
    praca: PracaName
    filters: UnicasFilters
    programas: List[DiarioProgramRow] = Field(default_factory=list)
    faixas_horarias: List[DiarioDaypartRow] = Field(default_factory=list)
    program_charts: List[DiarioProgramChart] = Field(default_factory=list)


# ============================================================
# IMPORTAÇÃO
# ============================================================

class ImportKind(str, Enum):
    spot = "spot"
    totais = "totais"


class ImportPreviewRequest(BaseModel):
    kind: ImportKind


class ImportUploadSummary(BaseModel):
    kind: ImportKind
    total_rows: int
    standardized_rows: int
    valid_rows: int = 0
    rejected_rows: int = 0
    rejection_reasons: Dict[str, int] = Field(default_factory=dict)
    source_files: List[str] = Field(default_factory=list)
    pracas_detectadas: List[PracaName]
    first_available: Optional[Union[date, datetime]] = None
    last_available: Optional[Union[date, datetime]] = None


class ImportPreviewRow(BaseModel):
    data: Dict[str, Union[str, int, float, None]]


class ImportRejectedRow(BaseModel):
    source_file: str
    row_number: int
    reason: str
    data: Dict[str, Union[str, int, float, None]] = Field(default_factory=dict)


class ImportPreviewResponse(BaseResponse):
    summary: ImportUploadSummary
    preview: List[Dict[str, Union[str, int, float, None]]]
    rejected_preview: List[ImportRejectedRow] = Field(default_factory=list)
    upload_token: Optional[str] = None


class DuplicateSampleRow(BaseModel):
    praca: PracaName
    key: str
    old: Optional[float] = None
    new: Optional[float] = None
    conflict_type: Literal["internal", "master"] = "master"
    source_file: Optional[str] = None
    row_number: Optional[int] = None


class DuplicateCheckResponse(BaseResponse):
    kind: ImportKind
    total_rows: int
    duplicated_rows: int
    new_rows: int
    internal_duplicated_rows: int = 0
    master_duplicated_rows: int = 0
    conflicting_keys: int = 0
    duplicated_by_praca: Dict[PracaName, int]
    duplicate_keys_by_praca: Dict[PracaName, List[str]]
    sample: List[DuplicateSampleRow]


class ImportCommitRequest(BaseModel):
    kind: ImportKind

    # ID futuro de sessão temporária de upload.
    # Na primeira implementação podemos usar arquivo temporário no backend.
    upload_token: Optional[str] = None

    # Se houver duplicados, só grava se allow_replace=True.
    allow_replace: bool = False


class ImportCommitResultByPraca(BaseModel):
    praca: PracaName
    linhas_upload_na_praca: int
    linhas_concat_before_dedup: int
    linhas_final_written: int
    linhas_inseridas: int = 0
    linhas_substituidas: int = 0


class ImportCommitResponse(BaseResponse):
    kind: ImportKind
    replaced_duplicates: bool
    results: List[ImportCommitResultByPraca]
    operation_id: Optional[str] = None
    inserted_rows: int = 0
    replaced_rows: int = 0
    rejected_rows: int = 0
    rolled_back: bool = False


# ============================================================
# HEALTH
# ============================================================

class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app_name: str
    version: str
    data_dir: str
