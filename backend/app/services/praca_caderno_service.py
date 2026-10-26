# backend/app/services/praca_caderno_service.py

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import (
    CadernoCorrelation,
    CadernoFilters,
    CadernoNormalizationBases,
    PracaCadernoAvailabilityItem,
    PracaCadernoAvailabilityResponse,
    PracaCadernoBlockPoint,
    PracaCadernoComparisonRequest,
    PracaCadernoComparisonResponse,
    PracaCadernoCurvePoint,
)
from app.repositories.factory import get_repository
from app.services.parsing_service import clean_float


# ============================================================
# CONFIGURAÇÃO DOS CADERNOS
# ============================================================

# O arquivo Ibope usa dia de exibição/caderno começando às 06:00 e terminando às 29:45.
# Assim, 24:00 a 29:45 pertencem ao mesmo dia de caderno, mas ao dia civil seguinte.
CADERNO_DAY_START_MINUTE = 6 * 60
CADERNO_MAX_MINUTE = 29 * 60 + 59
INSTAR_INTERVAL_MINUTES = 15

# Correção pontual somente em memória, aplicada após a agregação diária
# do Spot e antes da média entre os dias selecionados. O banco não é alterado.
SPOT_MANUAL_INTERPOLATION_PRACA = "Eptv Ribeirao"
SPOT_MANUAL_INTERPOLATION_DATE = date(2026, 5, 19)
SPOT_MANUAL_INTERPOLATION_START = 19 * 60 + 15  # 19:15
SPOT_MANUAL_INTERPOLATION_END = 20 * 60         # 20:00
SPOT_MANUAL_INTERPOLATION_ANCHOR_BEFORE = 19 * 60      # 19:00
SPOT_MANUAL_INTERPOLATION_ANCHOR_AFTER = 20 * 60 + 15  # 20:15

# São Carlos usa um CSV local de Spot, sem consultar o banco.
# O arquivo deve ficar em backend/data/instar/saocarlos/.
SAO_CARLOS_SPOT_PRACA = "Eptv Central"
SAO_CARLOS_SPOT_FOLDER_SLUG = "saocarlos"
SAO_CARLOS_SPOT_FILE_PATTERN = "Spot_SaoCarlos_*.csv"


@dataclass(frozen=True)
class CadernoConfig:
    name: str
    praca: str
    folder_slug: str
    file_keywords: tuple[str, ...]


CADERNOS: dict[str, CadernoConfig] = {
    "Varginha": CadernoConfig(
        name="Varginha",
        praca="Eptv Sul De Minas",
        folder_slug="varginha",
        file_keywords=(
            "varginha",
            "instarvarginha",
            "ibopevarginha",
        ),
    ),
    "Ribeirão": CadernoConfig(
        name="Ribeirão",
        praca="Eptv Ribeirao",
        folder_slug="ribeirao",
        file_keywords=(
            "ribeirao",
            "ribeirão",
            "ribeirao preto",
            "ribeirão preto",
            "instarribeirao",
            "instarribeirão",
            "iboperibeirao",
            "iboperibeirão",
        ),
    ),
    "São Carlos": CadernoConfig(
        name="São Carlos",
        praca="Eptv Central",
        folder_slug="saocarlos",
        file_keywords=(
            "sao carlos",
            "são carlos",
            "saocarlos",
            "sãocarlos",
            "instarsaocarlos",
            "instarsãocarlos",
            "ibopesaocarlos",
            "ibopesãocarlos",
        ),
    ),
}


INSTAR_COLUMNS = [
    "caderno",
    "praca",
    "data_caderno",
    "dow_idx",
    "caderno_minute",
    "block_start_dt",
    "rat_pct",
    "source_file",
]


# ============================================================
# HELPERS DE ARQUIVO / PARSE
# ============================================================


def _instar_root_dir() -> Path:
    settings = get_settings()
    return Path(settings.resolved_data_dir) / "instar"


def _normalize_text(value: object) -> str:
    return str(value or "").strip().lower()


def _matches_caderno_file(path: Path, config: CadernoConfig) -> bool:
    normalized_path = _normalize_text(path.as_posix())

    if config.folder_slug.lower() in normalized_path:
        return True

    return any(keyword.lower() in normalized_path for keyword in config.file_keywords)


def _find_caderno_files(config: CadernoConfig) -> list[Path]:
    root = _instar_root_dir()

    if not root.exists():
        return []

    files = [
        path
        for path in root.rglob("*.xlsx")
        if not path.name.startswith("~$") and _matches_caderno_file(path, config)
    ]

    return sorted(set(files))


def _pick_column(df: pd.DataFrame, aliases: Iterable[str]) -> Optional[str]:
    normalized = {_normalize_text(col): col for col in df.columns}

    for alias in aliases:
        found = normalized.get(_normalize_text(alias))
        if found is not None:
            return found

    return None


def _parse_date_series(series: pd.Series) -> pd.Series:
    text = series.astype(str).str.strip()

    iso_mask = text.str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)
    br_mask = text.str.match(r"^\d{1,2}/\d{1,2}/\d{4}$", na=False)

    out = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    if iso_mask.any():
        out.loc[iso_mask] = pd.to_datetime(
            text.loc[iso_mask],
            format="%Y-%m-%d",
            errors="coerce",
        )

    if br_mask.any():
        out.loc[br_mask] = pd.to_datetime(
            text.loc[br_mask],
            dayfirst=True,
            errors="coerce",
        )

    unresolved = out.isna()

    if unresolved.any():
        out.loc[unresolved] = pd.to_datetime(
            text.loc[unresolved],
            dayfirst=True,
            errors="coerce",
        )

    return out


def _parse_caderno_minute(value: object) -> Optional[int]:
    """
    Converte Hora Início para minuto do dia de caderno.

    Exemplos:
    - 09:30:00 -> 570
    - 24:15:00 -> 1455
    - 29:45:00 -> 1785
    - fração Excel 0,5 -> 720
    """
    if value is None:
        return None

    if isinstance(value, float) and np.isnan(value):
        return None

    if isinstance(value, pd.Timestamp):
        return int(value.hour) * 60 + int(value.minute)

    # datetime.time / datetime.datetime possuem hour/minute.
    if hasattr(value, "hour") and hasattr(value, "minute"):
        return int(value.hour) * 60 + int(value.minute)

    if isinstance(value, (int, float)):
        numeric = float(value)

        if 0 <= numeric <= 2:
            return int(round(numeric * 24 * 60))

    text = str(value).strip()

    if not text:
        return None

    text = text.replace(".", ":") if text.count(":") == 0 and text.count(".") == 1 else text
    parts = text.split(":")

    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
    except (TypeError, ValueError):
        return None

    if hour < 0 or hour > 29 or minute < 0 or minute > 59:
        return None

    return hour * 60 + minute


def _parse_rat_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")

    def parse_one(value: object) -> Optional[float]:
        if value is None:
            return None

        text = str(value).strip().replace("%", "")

        if not text:
            return None

        # 1.234,56 -> 1234.56
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        # 7,45 -> 7.45
        elif "," in text:
            text = text.replace(",", ".")

        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    return pd.to_numeric(series.apply(parse_one), errors="coerce")


def _read_instar_file(path: Path, config: CadernoConfig) -> pd.DataFrame:
    xls = pd.ExcelFile(path)
    selected_df: Optional[pd.DataFrame] = None

    for sheet_name in xls.sheet_names:
        candidate = xls.parse(sheet_name)

        if candidate is None or candidate.empty:
            continue

        data_col = _pick_column(candidate, ["Data", "Date"])
        time_col = _pick_column(
            candidate,
            ["Hora Início", "Hora Inicio", "Início", "Inicio", "Start"],
        )
        rat_col = _pick_column(
            candidate,
            ["Rat%", "Rat", "Audiência", "Audiencia", "Rating"],
        )

        if data_col and time_col and rat_col:
            selected_df = candidate[[data_col, time_col, rat_col]].copy()
            selected_df.columns = ["raw_date", "raw_time", "raw_rat"]
            break

    if selected_df is None or selected_df.empty:
        return pd.DataFrame(columns=INSTAR_COLUMNS)

    dates = _parse_date_series(selected_df["raw_date"])
    minutes = selected_df["raw_time"].apply(_parse_caderno_minute)
    rat = _parse_rat_series(selected_df["raw_rat"])

    out = pd.DataFrame(
        {
            "data_caderno": dates.dt.date,
            "caderno_minute": pd.to_numeric(minutes, errors="coerce"),
            "rat_pct": rat,
        }
    )

    out = out.dropna(subset=["data_caderno", "caderno_minute", "rat_pct"])
    out["caderno_minute"] = out["caderno_minute"].astype(int)

    out = out[
        (out["caderno_minute"] >= CADERNO_DAY_START_MINUTE)
        & (out["caderno_minute"] <= 29 * 60 + 45)
    ].copy()

    out["caderno"] = config.name
    out["praca"] = config.praca
    out["dow_idx"] = out["data_caderno"].apply(lambda d: int(pd.Timestamp(d).dayofweek))
    out["source_file"] = path.name

    day_offset = out["caderno_minute"] // 1440
    minute_real = out["caderno_minute"] % 1440

    out["block_start_dt"] = pd.to_datetime(out["data_caderno"]) + pd.to_timedelta(
        day_offset, unit="D"
    ) + pd.to_timedelta(minute_real, unit="m")

    # Uma linha por caderno/data/faixa. Caso haja duplicidade entre arquivos,
    # o último arquivo em ordem alfabética prevalece.
    out = out.sort_values(["data_caderno", "caderno_minute", "source_file"])
    out = out.drop_duplicates(
        subset=["caderno", "data_caderno", "caderno_minute"],
        keep="last",
    )

    return out[INSTAR_COLUMNS].reset_index(drop=True)


@lru_cache(maxsize=16)
def _load_caderno_cached(caderno: str, files_signature: tuple[tuple[str, float, int], ...]) -> pd.DataFrame:
    config = CADERNOS[caderno]
    frames: list[pd.DataFrame] = []

    for file_path, _, _ in files_signature:
        path = Path(file_path)

        try:
            frame = _read_instar_file(path, config)
        except Exception:
            continue

        if not frame.empty:
            frames.append(frame)

    if not frames:
        return pd.DataFrame(columns=INSTAR_COLUMNS)

    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values(["data_caderno", "caderno_minute", "source_file"])
    out = out.drop_duplicates(
        subset=["caderno", "data_caderno", "caderno_minute"],
        keep="last",
    )

    return out.reset_index(drop=True)


def load_caderno_data(caderno: str) -> pd.DataFrame:
    config = CADERNOS.get(caderno)

    if config is None:
        return pd.DataFrame(columns=INSTAR_COLUMNS)

    files = _find_caderno_files(config)
    signature = tuple(
        (str(path.resolve()), float(path.stat().st_mtime), int(path.stat().st_size))
        for path in files
    )

    return _load_caderno_cached(caderno, signature).copy()


def clear_caderno_cache() -> None:
    _load_caderno_cached.cache_clear()
    _load_sao_carlos_spot_cached.cache_clear()


# ============================================================
# DISPONIBILIDADE
# ============================================================


def get_praca_caderno_availability() -> PracaCadernoAvailabilityResponse:
    items: list[PracaCadernoAvailabilityItem] = []

    for caderno, config in CADERNOS.items():
        files = _find_caderno_files(config)
        df = load_caderno_data(caderno)

        items.append(
            PracaCadernoAvailabilityItem(
                caderno=caderno,
                praca=config.praca,
                files=[path.name for path in files],
                rows=int(len(df)),
                distinct_days=(
                    int(df["data_caderno"].nunique()) if not df.empty else 0
                ),
                first_available=(
                    min(df["data_caderno"]) if not df.empty else None
                ),
                last_available=(
                    max(df["data_caderno"]) if not df.empty else None
                ),
                interval_minutes=INSTAR_INTERVAL_MINUTES,
                first_minute=(
                    int(df["caderno_minute"].min()) if not df.empty else None
                ),
                last_minute=(
                    int(df["caderno_minute"].max()) if not df.empty else None
                ),
            )
        )

    return PracaCadernoAvailabilityResponse(
        success=True,
        message="Disponibilidade dos cadernos Ibope calculada.",
        items=items,
    )


# ============================================================
# FILTROS E ALINHAMENTO TEMPORAL
# ============================================================


def _filter_caderno_period(
    df: pd.DataFrame,
    start: date,
    end: date,
    filters: CadernoFilters,
) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=INSTAR_COLUMNS)

    out = df[
        (df["data_caderno"] >= start)
        & (df["data_caderno"] <= end)
    ].copy()

    if filters.dow_idx:
        out = out[out["dow_idx"].isin(filters.dow_idx)]

    out = out[
        (out["caderno_minute"] >= int(filters.min_start))
        & (out["caderno_minute"] <= int(filters.min_end))
    ].copy()

    return out


def _spot_to_caderno_keys(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(
            columns=[
                "dt",
                "data_caderno",
                "dow_idx",
                "caderno_minute",
                TVS_UNICAS_METRIC_COL,
            ]
        )

    out = df.copy()
    out["dt"] = pd.to_datetime(out["dt"], errors="coerce").dt.floor("min")
    out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        out[TVS_UNICAS_METRIC_COL],
        errors="coerce",
    )
    out = out.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])

    civil_minute = out["dt"].dt.hour * 60 + out["dt"].dt.minute
    belongs_previous_caderno = civil_minute < CADERNO_DAY_START_MINUTE

    out["data_caderno"] = out["dt"].dt.date
    out.loc[belongs_previous_caderno, "data_caderno"] = (
        out.loc[belongs_previous_caderno, "dt"] - pd.Timedelta(days=1)
    ).dt.date

    out["caderno_minute"] = civil_minute.astype(int)
    out.loc[belongs_previous_caderno, "caderno_minute"] += 1440
    out["dow_idx"] = out["data_caderno"].apply(lambda d: int(pd.Timestamp(d).dayofweek))

    return out


def _find_sao_carlos_spot_files() -> list[Path]:
    folder = _instar_root_dir() / SAO_CARLOS_SPOT_FOLDER_SLUG

    if not folder.exists():
        return []

    return sorted(
        path
        for path in folder.glob(SAO_CARLOS_SPOT_FILE_PATTERN)
        if path.is_file() and not path.name.startswith("~$")
    )


def _read_sao_carlos_spot_csv(path: Path) -> pd.DataFrame:
    """
    Lê o Spot minuto a minuto de São Carlos.

    Colunas esperadas no CSV:
    - dt_original_format
    - emissora_bool
    - qt_unique_devices_spot_por_emissora

    O arquivo continua minuto a minuto. A conversão para blocos de 15 minutos
    acontece posteriormente em _aggregate_spot_blocks.
    """
    frame: Optional[pd.DataFrame] = None
    last_error: Optional[Exception] = None

    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            frame = pd.read_csv(path, encoding=encoding)
            break
        except UnicodeDecodeError as error:
            last_error = error

    if frame is None:
        if last_error is not None:
            raise last_error
        return pd.DataFrame(columns=["dt", TVS_UNICAS_METRIC_COL])

    if frame.empty:
        return pd.DataFrame(columns=["dt", TVS_UNICAS_METRIC_COL])

    dt_col = _pick_column(
        frame,
        (
            "dt_original_format",
            "dt",
            "datetime",
            "data_hora",
            "data hora",
        ),
    )
    metric_col = _pick_column(
        frame,
        (
            "qt_unique_devices_spot_por_emissora",
            TVS_UNICAS_METRIC_COL,
            "qt_unique_devices",
            "tvs_unicas",
            "tvs únicas",
        ),
    )
    emissora_col = _pick_column(
        frame,
        (
            "emissora_bool",
            "emissora",
            "praca",
            "praça",
        ),
    )

    if dt_col is None or metric_col is None:
        raise ValueError(
            f"CSV de Spot inválido ({path.name}). "
            "Esperado: dt_original_format e "
            "qt_unique_devices_spot_por_emissora."
        )

    selected_columns = [dt_col, metric_col]
    if emissora_col is not None:
        selected_columns.append(emissora_col)

    out = frame[selected_columns].copy()
    out["dt"] = pd.to_datetime(out[dt_col], errors="coerce")
    out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        out[metric_col],
        errors="coerce",
    )

    if emissora_col is not None:
        emissora = out[emissora_col].astype(str).str.strip()
        central_mask = emissora.str.contains(
            r"eptv\s+central",
            case=False,
            regex=True,
            na=False,
        )
        if central_mask.any():
            out = out.loc[central_mask].copy()
            emissora = out[emissora_col].astype(str).str.strip()

        # Caso o arquivo contenha mais de uma linha para o mesmo minuto,
        # prioriza a linha Coletado e usa Estimado apenas como fallback.
        out["_source_priority"] = np.where(
            emissora.str.contains("coletado", case=False, na=False),
            0,
            1,
        )
    else:
        out["_source_priority"] = 0

    out = out.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])
    if out.empty:
        return pd.DataFrame(columns=["dt", TVS_UNICAS_METRIC_COL])

    out["dt"] = out["dt"].dt.floor("min")
    out = out.sort_values(["dt", "_source_priority"])
    out = out.drop_duplicates(subset=["dt"], keep="first")

    return out[["dt", TVS_UNICAS_METRIC_COL]].reset_index(drop=True)


@lru_cache(maxsize=8)
def _load_sao_carlos_spot_cached(
    files_signature: tuple[tuple[str, float, int], ...],
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []

    for file_path, _, _ in files_signature:
        path = Path(file_path)
        frame = _read_sao_carlos_spot_csv(path)

        if frame.empty:
            continue

        frame = frame.copy()
        frame["_source_file"] = path.name
        frames.append(frame)

    if not frames:
        return pd.DataFrame(columns=["dt", TVS_UNICAS_METRIC_COL])

    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values(["dt", "_source_file"])
    out = out.drop_duplicates(subset=["dt"], keep="last")

    return out[["dt", TVS_UNICAS_METRIC_COL]].reset_index(drop=True)


def load_sao_carlos_spot_data() -> pd.DataFrame:
    files = _find_sao_carlos_spot_files()

    signature = tuple(
        (
            str(path.resolve()),
            float(path.stat().st_mtime),
            int(path.stat().st_size),
        )
        for path in files
    )

    return _load_sao_carlos_spot_cached(signature).copy()


def _load_spot_caderno_period(
    praca: str,
    start: date,
    end: date,
    filters: CadernoFilters,
) -> pd.DataFrame:
    # Somente São Carlos/EPTV Central usa o CSV local corrigido.
    # As demais praças continuam consultando o repository/banco normalmente.
    if praca == SAO_CARLOS_SPOT_PRACA:
        raw = load_sao_carlos_spot_data()
    else:
        repo = get_repository()

        # O último bloco do caderno cai no dia civil seguinte; por isso
        # ampliamos a consulta até end + 1 dia.
        raw = repo.get_tvs_unicas_period(
            praca=praca,
            start=start,
            end=end + timedelta(days=1),
            dow_idx=[],
            min_start=0,
            min_end=1439,
        )

    out = _spot_to_caderno_keys(raw)

    if out.empty:
        return out

    effective_min_start = int(filters.min_start)
    # min_end identifica o início do último bloco Ibope selecionado.
    # Carregamos o bloco inteiro no Spot para que, por exemplo, 08:30
    # represente corretamente a faixa 08:30–08:44 na comparação.
    effective_min_end = min(
        CADERNO_MAX_MINUTE,
        (
            int(filters.min_end) // INSTAR_INTERVAL_MINUTES
        ) * INSTAR_INTERVAL_MINUTES
        + INSTAR_INTERVAL_MINUTES
        - 1,
    )

    # Quando o período inclui a correção manual de Ribeirão e o recorte de
    # horário toca a faixa corrigida, mantemos também os dois blocos-âncora
    # (19:00 e 20:15) apenas em memória. Eles são necessários para a
    # interpolação, mas serão removidos novamente se estiverem fora do eixo
    # solicitado pela pessoa usuária.
    correction_date_is_in_period = (
        praca == SPOT_MANUAL_INTERPOLATION_PRACA
        and start <= SPOT_MANUAL_INTERPOLATION_DATE <= end
    )
    correction_window_intersects_filter = (
        effective_min_start <= SPOT_MANUAL_INTERPOLATION_END
        and effective_min_end >= SPOT_MANUAL_INTERPOLATION_START
    )

    if correction_date_is_in_period and correction_window_intersects_filter:
        effective_min_start = min(
            effective_min_start,
            SPOT_MANUAL_INTERPOLATION_ANCHOR_BEFORE,
        )
        effective_min_end = max(
            effective_min_end,
            SPOT_MANUAL_INTERPOLATION_ANCHOR_AFTER,
        )

    out = out[
        (out["data_caderno"] >= start)
        & (out["data_caderno"] <= end)
        & (out["caderno_minute"] >= effective_min_start)
        & (out["caderno_minute"] <= effective_min_end)
    ].copy()

    if filters.dow_idx:
        out = out[out["dow_idx"].isin(filters.dow_idx)]

    out = _apply_manual_spot_interpolation_to_raw(
        out,
        praca,
    )

    return out


# ============================================================
# AGREGAÇÃO / NORMALIZAÇÃO / CORRELAÇÃO
# ============================================================


def _mean_curve(df: pd.DataFrame, value_col: str) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)

    tmp = df[["caderno_minute", value_col]].copy()
    tmp[value_col] = pd.to_numeric(tmp[value_col], errors="coerce")
    tmp = tmp.dropna(subset=["caderno_minute", value_col])

    if tmp.empty:
        return pd.Series(dtype=float)

    curve = tmp.groupby("caderno_minute")[value_col].mean().sort_index()
    curve.index = curve.index.astype(int)

    return curve.astype(float)


def _expand_block_curve(
    block_curve: pd.Series,
    min_start: int,
    min_end: int,
) -> pd.Series:
    if block_curve is None or block_curve.empty:
        return pd.Series(dtype=float)

    values: dict[int, float] = {}

    for block_start, value in block_curve.items():
        start = int(block_start)

        for minute in range(start, start + INSTAR_INTERVAL_MINUTES):
            if min_start <= minute <= min_end:
                values[minute] = float(value)

    if not values:
        return pd.Series(dtype=float)

    return pd.Series(values, dtype=float).sort_index()


def _block_starts(min_start: int, min_end: int) -> list[int]:
    first = (int(min_start) // INSTAR_INTERVAL_MINUTES) * INSTAR_INTERVAL_MINUTES
    last = (int(min_end) // INSTAR_INTERVAL_MINUTES) * INSTAR_INTERVAL_MINUTES

    return list(range(first, last + 1, INSTAR_INTERVAL_MINUTES))


def _apply_manual_spot_interpolation_to_raw(
    df: pd.DataFrame,
    praca: Optional[str],
) -> pd.DataFrame:
    """
    Corrige, somente em memória, o Spot de Ribeirão no dia 19/05/2026.

    A correção é aplicada ANTES da agregação em blocos de 15 minutos. Isso
    garante que os blocos 19:15, 19:30, 19:45 e 20:00 sejam efetivamente
    substituídos, mesmo quando os registros originais existem com valores
    anômalos ou quando há minutos ausentes.

    Pontos de apoio:
    - média real do bloco 19:00–19:14;
    - média real do bloco 20:15–20:29.

    O banco não é alterado.
    """
    if df is None or df.empty:
        return df

    if praca != SPOT_MANUAL_INTERPOLATION_PRACA:
        return df

    required_columns = {
        "data_caderno",
        "caderno_minute",
        TVS_UNICAS_METRIC_COL,
    }
    if not required_columns.issubset(df.columns):
        return df

    out = df.copy()
    out["data_caderno"] = pd.to_datetime(
        out["data_caderno"], errors="coerce"
    ).dt.date
    out["caderno_minute"] = pd.to_numeric(
        out["caderno_minute"], errors="coerce"
    )
    out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        out[TVS_UNICAS_METRIC_COL], errors="coerce"
    )

    target_date = SPOT_MANUAL_INTERPOLATION_DATE
    date_mask = out["data_caderno"] == target_date
    if not date_mask.any():
        return out

    def block_mean(block_start: int) -> Optional[float]:
        block_end = block_start + INSTAR_INTERVAL_MINUTES - 1
        values = out.loc[
            date_mask
            & (out["caderno_minute"] >= block_start)
            & (out["caderno_minute"] <= block_end),
            TVS_UNICAS_METRIC_COL,
        ].dropna()

        if values.empty:
            return None

        value = float(values.mean())
        return value if np.isfinite(value) else None

    before_value = block_mean(SPOT_MANUAL_INTERPOLATION_ANCHOR_BEFORE)
    after_value = block_mean(SPOT_MANUAL_INTERPOLATION_ANCHOR_AFTER)

    if before_value is None or after_value is None:
        return out

    target_blocks = list(
        range(
            SPOT_MANUAL_INTERPOLATION_START,
            SPOT_MANUAL_INTERPOLATION_END + 1,
            INSTAR_INTERVAL_MINUTES,
        )
    )

    total_span = float(
        SPOT_MANUAL_INTERPOLATION_ANCHOR_AFTER
        - SPOT_MANUAL_INTERPOLATION_ANCHOR_BEFORE
    )

    target_minute_start = SPOT_MANUAL_INTERPOLATION_START
    target_minute_end = (
        SPOT_MANUAL_INTERPOLATION_END
        + INSTAR_INTERVAL_MINUTES
        - 1
    )

    # Remove os minutos originais da faixa problemática.
    keep_mask = ~(
        date_mask
        & (out["caderno_minute"] >= target_minute_start)
        & (out["caderno_minute"] <= target_minute_end)
    )
    out = out.loc[keep_mask].copy()

    replacement_rows: list[dict[str, object]] = []

    for block_start in target_blocks:
        fraction = (
            block_start - SPOT_MANUAL_INTERPOLATION_ANCHOR_BEFORE
        ) / total_span
        interpolated_value = (
            float(before_value)
            + (float(after_value) - float(before_value)) * fraction
        )

        for minute in range(
            block_start,
            block_start + INSTAR_INTERVAL_MINUTES,
        ):
            row: dict[str, object] = {column: None for column in out.columns}
            row["data_caderno"] = target_date
            row["caderno_minute"] = int(minute)
            row[TVS_UNICAS_METRIC_COL] = float(interpolated_value)

            if "dow_idx" in row:
                row["dow_idx"] = int(pd.Timestamp(target_date).dayofweek)

            replacement_rows.append(row)

    if replacement_rows:
        out = pd.concat(
            [out, pd.DataFrame(replacement_rows, columns=out.columns)],
            ignore_index=True,
        )

    return out.sort_values(
        ["data_caderno", "caderno_minute"]
    ).reset_index(drop=True)

def _aggregate_spot_blocks(
    df: pd.DataFrame,
    min_start: int,
    min_end: int,
    praca: Optional[str] = None,
) -> pd.Series:
    """
    Agrega o Spot em duas etapas:

    1. calcula a média de cada bloco de 15 minutos em cada dia;
    2. calcula a média dos blocos entre todos os dias selecionados.

    A correção pontual de 19/05/2026 é aplicada antes desta função, ainda
    nos registros em memória, para garantir a substituição real da faixa.
    """
    if df is None or df.empty:
        return pd.Series(dtype=float)

    required_columns = {
        "data_caderno",
        "caderno_minute",
        TVS_UNICAS_METRIC_COL,
    }
    if not required_columns.issubset(df.columns):
        return pd.Series(dtype=float)

    tmp = df[
        [
            "data_caderno",
            "caderno_minute",
            TVS_UNICAS_METRIC_COL,
        ]
    ].copy()

    tmp["data_caderno"] = pd.to_datetime(
        tmp["data_caderno"],
        errors="coerce",
    ).dt.date
    tmp["caderno_minute"] = pd.to_numeric(
        tmp["caderno_minute"],
        errors="coerce",
    )
    tmp[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        tmp[TVS_UNICAS_METRIC_COL],
        errors="coerce",
    )
    tmp = tmp.dropna(
        subset=[
            "data_caderno",
            "caderno_minute",
            TVS_UNICAS_METRIC_COL,
        ]
    )

    if tmp.empty:
        return pd.Series(dtype=float)

    tmp["caderno_minute"] = tmp["caderno_minute"].astype(int)
    tmp["block_start"] = (
        tmp["caderno_minute"] // INSTAR_INTERVAL_MINUTES
    ) * INSTAR_INTERVAL_MINUTES

    first_block = (
        int(min_start) // INSTAR_INTERVAL_MINUTES
    ) * INSTAR_INTERVAL_MINUTES
    last_block = (
        int(min_end) // INSTAR_INTERVAL_MINUTES
    ) * INSTAR_INTERVAL_MINUTES

    # Primeiro, uma média por dia e por bloco. Mantemos temporariamente os
    # blocos-âncora que possam ter sido carregados para a correção pontual.
    daily_blocks = (
        tmp.groupby(
            ["data_caderno", "block_start"],
            as_index=False,
        )[TVS_UNICAS_METRIC_COL]
        .mean()
        .sort_values(["data_caderno", "block_start"])
    )

    # Agora respeitamos exatamente o recorte de horário solicitado.
    daily_blocks = daily_blocks[
        (daily_blocks["block_start"] >= first_block)
        & (daily_blocks["block_start"] <= last_block)
    ].copy()

    if daily_blocks.empty:
        return pd.Series(dtype=float)

    # Depois, média simples entre os dias selecionados.
    curve = (
        daily_blocks.groupby("block_start")[TVS_UNICAS_METRIC_COL]
        .mean()
        .sort_index()
    )
    curve.index = curve.index.astype(int)

    return curve.astype(float)


def _aggregate_instar_blocks(df: pd.DataFrame) -> pd.Series:
    return _mean_curve(df, "rat_pct")


def _combined_mean(series_list: Iterable[pd.Series]) -> Optional[float]:
    values: list[float] = []

    for series in series_list:
        if series is None or series.empty:
            continue

        numeric = pd.to_numeric(series, errors="coerce").dropna()
        values.extend(float(value) for value in numeric.tolist())

    if not values:
        return None

    mean_value = float(np.mean(values))

    if not np.isfinite(mean_value) or mean_value == 0:
        return None

    return mean_value


def _normalize_value(value: object, base: Optional[float]) -> Optional[float]:
    if base is None or value is None or pd.isna(value):
        return None

    return clean_float(float(value) / float(base) * 100.0)


def _series_value(series: pd.Series, key: int) -> Optional[float]:
    if series is None or series.empty or key not in series.index:
        return None

    value = series.get(key)

    if value is None or pd.isna(value):
        return None

    return float(value)


def _minute_label(minute: int) -> str:
    minute_int = int(minute)
    hour = minute_int // 60
    minute_of_hour = minute_int % 60
    return f"{hour:02d}:{minute_of_hour:02d}"


def _block_label(start_min: int) -> str:
    end_min = int(start_min) + INSTAR_INTERVAL_MINUTES - 1
    return f"{_minute_label(start_min)}–{_minute_label(end_min)}"


def _correlation(
    spot_blocks: pd.Series,
    instar_blocks: pd.Series,
) -> CadernoCorrelation:
    aligned = pd.concat(
        [
            spot_blocks.rename("spot"),
            instar_blocks.rename("instar"),
        ],
        axis=1,
        join="inner",
    ).dropna()

    count = int(len(aligned))

    if count < 2:
        return CadernoCorrelation(
            pearson=None,
            spearman=None,
            aligned_blocks=count,
        )

    # Pearson pode ser calculado diretamente pelo pandas/numpy.
    pearson = aligned["spot"].corr(aligned["instar"], method="pearson")

    # Spearman é a correlação de Pearson aplicada aos ranks.
    # Fazemos explicitamente para não depender do pacote scipy, que não faz
    # parte das dependências atuais do GloboSpot.
    spot_rank = aligned["spot"].rank(method="average")
    instar_rank = aligned["instar"].rank(method="average")
    spearman = spot_rank.corr(instar_rank, method="pearson")

    return CadernoCorrelation(
        pearson=clean_float(pearson),
        spearman=clean_float(spearman),
        aligned_blocks=count,
    )


def _count_days(df: pd.DataFrame) -> int:
    if df is None or df.empty or "data_caderno" not in df.columns:
        return 0

    return int(df["data_caderno"].nunique())


# ============================================================
# RESPOSTA PRINCIPAL
# ============================================================


def get_praca_caderno_comparison(
    request: PracaCadernoComparisonRequest,
) -> PracaCadernoComparisonResponse:
    config = CADERNOS.get(request.caderno)

    if config is None:
        return PracaCadernoComparisonResponse(
            success=False,
            message=f"Caderno não configurado: {request.caderno}.",
            caderno=request.caderno,
            praca=request.praca,
            filters=request.filters,
            source_files=[],
            normalization=CadernoNormalizationBases(),
            correlation_ref=CadernoCorrelation(),
            correlation_comp=CadernoCorrelation(),
            curve=[],
            blocks=[],
        )

    if request.praca != config.praca:
        return PracaCadernoComparisonResponse(
            success=False,
            message=(
                f"O caderno {request.caderno} está vinculado à praça {config.praca}."
            ),
            caderno=request.caderno,
            praca=request.praca,
            filters=request.filters,
            source_files=[],
            normalization=CadernoNormalizationBases(),
            correlation_ref=CadernoCorrelation(),
            correlation_comp=CadernoCorrelation(),
            curve=[],
            blocks=[],
        )

    instar_all = load_caderno_data(request.caderno)

    if instar_all.empty:
        return PracaCadernoComparisonResponse(
            success=False,
            message=(
                "Nenhum arquivo Ibope válido foi encontrado em "
                f"{_instar_root_dir()}."
            ),
            caderno=request.caderno,
            praca=request.praca,
            filters=request.filters,
            source_files=[],
            normalization=CadernoNormalizationBases(),
            correlation_ref=CadernoCorrelation(),
            correlation_comp=CadernoCorrelation(),
            curve=[],
            blocks=[],
        )

    filters = request.filters

    instar_ref = _filter_caderno_period(
        instar_all,
        filters.ref_start,
        filters.ref_end,
        filters,
    )
    instar_comp = _filter_caderno_period(
        instar_all,
        filters.comp_start,
        filters.comp_end,
        filters,
    )

    try:
        spot_ref = _load_spot_caderno_period(
            request.praca,
            filters.ref_start,
            filters.ref_end,
            filters,
        )
        spot_comp = _load_spot_caderno_period(
            request.praca,
            filters.comp_start,
            filters.comp_end,
            filters,
        )
    except Exception as error:
        return PracaCadernoComparisonResponse(
            success=False,
            message=f"Erro ao consultar TVs Únicas no banco: {error}",
            caderno=request.caderno,
            praca=request.praca,
            filters=request.filters,
            source_files=sorted(instar_all["source_file"].dropna().unique().tolist()),
            normalization=CadernoNormalizationBases(),
            correlation_ref=CadernoCorrelation(),
            correlation_comp=CadernoCorrelation(),
            curve=[],
            blocks=[],
        )

    # Spot e Ibope são comparados na mesma granularidade: blocos de 15 minutos.
    # O Spot é a média dos registros minuto a minuto dentro de cada bloco.
    spot_blocks_ref = _aggregate_spot_blocks(
        spot_ref,
        filters.min_start,
        filters.min_end,
        praca=request.praca,
    )
    spot_blocks_comp = _aggregate_spot_blocks(
        spot_comp,
        filters.min_start,
        filters.min_end,
        praca=request.praca,
    )

    instar_blocks_ref = _aggregate_instar_blocks(instar_ref)
    instar_blocks_comp = _aggregate_instar_blocks(instar_comp)

    # A curva minuto a minuto é apenas uma expansão visual em degraus.
    # O valor do bloco permanece constante durante seus 15 minutos.
    spot_curve_ref = _expand_block_curve(
        spot_blocks_ref,
        filters.min_start,
        filters.min_end,
    )
    spot_curve_comp = _expand_block_curve(
        spot_blocks_comp,
        filters.min_start,
        filters.min_end,
    )
    instar_curve_ref = _expand_block_curve(
        instar_blocks_ref,
        filters.min_start,
        filters.min_end,
    )
    instar_curve_comp = _expand_block_curve(
        instar_blocks_comp,
        filters.min_start,
        filters.min_end,
    )

    spot_base = _combined_mean([spot_blocks_ref, spot_blocks_comp])
    instar_base = _combined_mean([instar_blocks_ref, instar_blocks_comp])

    curve: list[PracaCadernoCurvePoint] = []

    for minute in range(int(filters.min_start), int(filters.min_end) + 1):
        spot_ref_value = _series_value(spot_curve_ref, minute)
        instar_ref_value = _series_value(instar_curve_ref, minute)
        spot_comp_value = _series_value(spot_curve_comp, minute)
        instar_comp_value = _series_value(instar_curve_comp, minute)

        curve.append(
            PracaCadernoCurvePoint(
                minute=minute,
                label=_minute_label(minute),
                spot_ref=clean_float(spot_ref_value),
                instar_ref=clean_float(instar_ref_value),
                spot_comp=clean_float(spot_comp_value),
                instar_comp=clean_float(instar_comp_value),
                spot_ref_index=_normalize_value(spot_ref_value, spot_base),
                instar_ref_index=_normalize_value(instar_ref_value, instar_base),
                spot_comp_index=_normalize_value(spot_comp_value, spot_base),
                instar_comp_index=_normalize_value(instar_comp_value, instar_base),
            )
        )

    blocks: list[PracaCadernoBlockPoint] = []

    for block_start in _block_starts(filters.min_start, filters.min_end):
        spot_ref_value = _series_value(spot_blocks_ref, block_start)
        instar_ref_value = _series_value(instar_blocks_ref, block_start)
        spot_comp_value = _series_value(spot_blocks_comp, block_start)
        instar_comp_value = _series_value(instar_blocks_comp, block_start)

        blocks.append(
            PracaCadernoBlockPoint(
                start_min=block_start,
                end_min=block_start + INSTAR_INTERVAL_MINUTES - 1,
                label=_block_label(block_start),
                spot_ref=clean_float(spot_ref_value),
                instar_ref=clean_float(instar_ref_value),
                spot_comp=clean_float(spot_comp_value),
                instar_comp=clean_float(instar_comp_value),
                spot_ref_index=_normalize_value(spot_ref_value, spot_base),
                instar_ref_index=_normalize_value(instar_ref_value, instar_base),
                spot_comp_index=_normalize_value(spot_comp_value, spot_base),
                instar_comp_index=_normalize_value(instar_comp_value, instar_base),
            )
        )

    missing_messages: list[str] = []

    if instar_ref.empty:
        missing_messages.append("sem Ibope na referência")
    if instar_comp.empty:
        missing_messages.append("sem Ibope no comparativo")
    if spot_ref.empty:
        missing_messages.append("sem Spot na referência")
    if spot_comp.empty:
        missing_messages.append("sem Spot no comparativo")

    message = "Comparação Praça Caderno calculada."

    if missing_messages:
        message += " Atenção: " + ", ".join(missing_messages) + "."

    return PracaCadernoComparisonResponse(
        success=True,
        message=message,
        caderno=request.caderno,
        praca=request.praca,
        filters=request.filters,
        source_files=sorted(instar_all["source_file"].dropna().unique().tolist()),
        spot_days_ref=_count_days(spot_ref),
        spot_days_comp=_count_days(spot_comp),
        instar_days_ref=_count_days(instar_ref),
        instar_days_comp=_count_days(instar_comp),
        normalization=CadernoNormalizationBases(
            method="indice_base_100_media_combinada",
            spot_base=clean_float(spot_base),
            instar_base=clean_float(instar_base),
        ),
        correlation_ref=_correlation(spot_blocks_ref, instar_blocks_ref),
        correlation_comp=_correlation(spot_blocks_comp, instar_blocks_comp),
        curve=curve,
        blocks=blocks,
    )
