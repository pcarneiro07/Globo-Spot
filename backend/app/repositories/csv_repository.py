# backend/app/repositories/csv_repository.py

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.services.filters_service import (
    add_time_keys,
    agg_curve,
    apply_unicas_filters,
)
from app.services.grades_service import (
    clear_grades_cache,
    load_all_grades_raw,
    resolve_grade_dates,
)
from app.services.masters_service import (
    get_spot_master_path,
    get_totais_master_path,
    read_master_spot,
    read_master_totais,
)


def _file_signature(path: Path) -> tuple[str, int, int]:
    resolved = path.resolve()
    if not resolved.exists():
        return str(resolved), 0, 0
    stat = resolved.stat()
    return str(resolved), int(stat.st_mtime_ns), int(stat.st_size)


@lru_cache(maxsize=12)
def _load_spot_master_cached(
    praca: str,
    _path: str,
    _mtime_ns: int,
    _size: int,
) -> pd.DataFrame:
    return read_master_spot(praca)


@lru_cache(maxsize=12)
def _load_totais_master_cached(
    praca: str,
    _path: str,
    _mtime_ns: int,
    _size: int,
) -> pd.DataFrame:
    return read_master_totais(praca)


def clear_csv_repository_cache(kind: Optional[str] = None) -> None:
    """Invalida somente caches locais relacionados ao conjunto informado."""
    if kind in {None, "spot"}:
        _load_spot_master_cached.cache_clear()
    if kind in {None, "totais"}:
        _load_totais_master_cached.cache_clear()
    if kind in {None, "grades"}:
        clear_grades_cache()


class CsvRepository:
    """
    Repositório da fonte CSV/Excel local.

    Ele mantém o comportamento legado:
    - carrega mestres locais;
    - filtra com pandas;
    - devolve DataFrames no formato esperado pelos services.
    """

    source_name = "csv"

    # ============================================================
    # TVs ÚNICAS
    # ============================================================

    def get_tvs_unicas_period(
        self,
        praca: str,
        start: date,
        end: date,
        dow_idx: Optional[List[int]] = None,
        min_start: Optional[int] = None,
        min_end: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Retorna TVs Únicas minuto a minuto já filtradas.

        Saída esperada:
        - dt
        - praça_identificada
        - qt_unique_devices_spot_por_emissora
        - _dt
        - _minute_of_day
        - _dow
        - _date
        """
        signature = _file_signature(get_spot_master_path(praca))
        df = _load_spot_master_cached(praca, *signature).copy()

        if df.empty:
            return pd.DataFrame(
                columns=[
                    "dt",
                    "praça_identificada",
                    TVS_UNICAS_METRIC_COL,
                    "_dt",
                    "_minute_of_day",
                    "_dow",
                    "_date",
                ]
            )

        df = add_time_keys(df)

        return apply_unicas_filters(
            df=df,
            start=pd.Timestamp(start),
            end=pd.Timestamp(end),
            dow_idx=dow_idx or [],
            min_start=min_start,
            min_end=min_end,
        )

    def get_tvs_unicas_curve_and_mean(
        self,
        praca: str,
        start: date,
        end: date,
        dow_idx: Optional[List[int]] = None,
        min_start: Optional[int] = None,
        min_end: Optional[int] = None,
    ) -> Tuple[float, pd.Series]:
        """
        Retorna:
        - média geral do período filtrado;
        - curva média por minuto do dia.
        """
        df = self.get_tvs_unicas_period(
            praca=praca,
            start=start,
            end=end,
            dow_idx=dow_idx,
            min_start=min_start,
            min_end=min_end,
        )

        if df is None or df.empty:
            return np.nan, pd.Series(dtype=float)

        metric = pd.to_numeric(df[TVS_UNICAS_METRIC_COL], errors="coerce")
        mean_value = float(metric.mean()) if metric.notna().any() else np.nan
        curve = agg_curve(df, TVS_UNICAS_METRIC_COL)

        return mean_value, curve

    # ============================================================
    # TVs TOTAIS
    # ============================================================

    def get_tvs_totais_praca(
        self,
        praca: str,
        start: Optional[date] = None,
        end: Optional[date] = None,
    ) -> pd.DataFrame:
        """
        Retorna TVs Totais para uma praça usando CSV local.
        """
        signature = _file_signature(get_totais_master_path(praca))
        df = _load_totais_master_cached(praca, *signature).copy()

        if df.empty:
            return pd.DataFrame(columns=["Data", "Praça", "Valor"])

        df["Data"] = pd.to_datetime(df["Data"], errors="coerce", dayfirst=True).dt.date
        df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")
        df["Praça"] = df["Praça"].astype(str)

        df = df.dropna(subset=["Data", "Praça", "Valor"])

        if start is not None:
            start_d = pd.to_datetime(start).date()
            df = df[df["Data"] >= start_d].copy()

        if end is not None:
            end_d = pd.to_datetime(end).date()
            df = df[df["Data"] <= end_d].copy()

        return df[["Data", "Praça", "Valor"]].sort_values("Data").copy()

    # ============================================================
    # GRADES
    # ============================================================

    def get_grades_for_years(self, years_try: List[int]) -> pd.DataFrame:
        """
        Retorna grades locais no mesmo formato do SynapseRepository.
        """
        raw = load_all_grades_raw()

        if raw is None or raw.empty:
            return pd.DataFrame(
                columns=[
                    "day",
                    "month",
                    "year",
                    "praca",
                    "programa",
                    "start_min",
                    "end_min",
                    "file",
                    "date",
                ]
            )

        return resolve_grade_dates(raw, years_try)
