# backend/app/services/faixas_horarias_service.py

from calendar import monthrange
from datetime import date, timedelta
from typing import Optional

import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import (
    FaixasHorariasAggregation,
    FaixasHorariasKpi,
    FaixasHorariasPoint,
    FaixasHorariasRequest,
    FaixasHorariasResponse,
)
from app.repositories.factory import get_repository
from app.services.filters_service import add_time_keys
from app.services.parsing_service import clean_float


def _prepare_period(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza as chaves usadas no calculo sem depender do repository ativo."""
    out = add_time_keys(df)

    if "_dow_idx" not in out.columns:
        if "_dow" in out.columns:
            out["_dow_idx"] = out["_dow"]
        elif "_dt" in out.columns:
            out["_dow_idx"] = out["_dt"].dt.dayofweek

    required = {
        "_date",
        "_dow_idx",
        "_minute_of_day",
        TVS_UNICAS_METRIC_COL,
    }
    missing = sorted(required.difference(out.columns))
    if missing:
        raise KeyError(f"Colunas obrigatorias ausentes em TVs Unicas: {', '.join(missing)}")

    return out


def _build_daily_means(df: pd.DataFrame) -> pd.DataFrame:
    """Calcula uma media por dia a partir dos minutos disponiveis."""
    columns = ["date", "value"]
    if df is None or df.empty:
        return pd.DataFrame(columns=columns)

    out = _prepare_period(df)
    out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        out[TVS_UNICAS_METRIC_COL],
        errors="coerce",
    )
    out = out.dropna(subset=["_date", TVS_UNICAS_METRIC_COL])

    if out.empty:
        return pd.DataFrame(columns=columns)

    daily = (
        out.groupby("_date", as_index=False)[TVS_UNICAS_METRIC_COL]
        .mean()
        .rename(columns={"_date": "date", TVS_UNICAS_METRIC_COL: "value"})
        .sort_values("date")
        .reset_index(drop=True)
    )
    daily["date"] = pd.to_datetime(daily["date"]).dt.date
    return daily[columns]


def _eligible_dates(start: date, end: date, dow_idx: list[int]) -> list[date]:
    days = pd.date_range(start=start, end=end, freq="D")
    selected = set(dow_idx) if dow_idx else set(range(7))
    return [item.date() for item in days if item.dayofweek in selected]


def _format_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _month_label(value: date) -> str:
    month_names = (
        "jan",
        "fev",
        "mar",
        "abr",
        "mai",
        "jun",
        "jul",
        "ago",
        "set",
        "out",
        "nov",
        "dez",
    )
    return f"{month_names[value.month - 1]}/{value.year}"


def _period_rows(
    daily: pd.DataFrame,
    aggregation: FaixasHorariasAggregation,
    start: date,
    end: date,
    dow_idx: list[int],
) -> list[dict]:
    eligible = _eligible_dates(start, end, dow_idx)
    if not eligible:
        return []

    value_by_date = {
        row.date: clean_float(row.value)
        for row in daily.itertuples(index=False)
    }

    if aggregation == "diario":
        return [
            {
                "start": current,
                "end": current,
                "label": _format_date(current),
                "value": value_by_date.get(current),
            }
            for current in eligible
        ]

    frame = pd.DataFrame({"date": pd.to_datetime(eligible)})
    frame["value"] = frame["date"].dt.date.map(value_by_date)

    if aggregation == "semanal":
        frame["period_start"] = frame["date"] - pd.to_timedelta(
            frame["date"].dt.dayofweek,
            unit="D",
        )
        groups = frame.groupby("period_start", sort=True, dropna=False)

        rows = []
        for period_start, group in groups:
            start_date = period_start.date()
            end_date = start_date + timedelta(days=6)
            rows.append(
                {
                    "start": start_date,
                    "end": end_date,
                    "label": f"{_format_date(start_date)} a {_format_date(end_date)}",
                    "value": clean_float(group["value"].mean()),
                }
            )
        return rows

    frame["year"] = frame["date"].dt.year
    frame["month"] = frame["date"].dt.month
    groups = frame.groupby(["year", "month"], sort=True, dropna=False)

    rows = []
    for (year, month), group in groups:
        start_date = date(int(year), int(month), 1)
        end_date = date(int(year), int(month), monthrange(int(year), int(month))[1])
        rows.append(
            {
                "start": start_date,
                "end": end_date,
                "label": _month_label(start_date),
                "value": clean_float(group["value"].mean()),
            }
        )
    return rows


def _axis_label(aggregation: FaixasHorariasAggregation, index: int) -> str:
    prefix = {
        "diario": "Dia",
        "semanal": "Semana",
        "mensal": "Mês",
    }[aggregation]
    return f"{prefix} {index}"


def _build_series(
    ref_rows: list[dict],
    comp_rows: list[dict],
    aggregation: FaixasHorariasAggregation,
) -> list[FaixasHorariasPoint]:
    points: list[FaixasHorariasPoint] = []

    for position in range(max(len(ref_rows), len(comp_rows))):
        ref = ref_rows[position] if position < len(ref_rows) else None
        comp = comp_rows[position] if position < len(comp_rows) else None
        index = position + 1

        points.append(
            FaixasHorariasPoint(
                index=index,
                label=_axis_label(aggregation, index),
                ref_label=ref["label"] if ref else None,
                comp_label=comp["label"] if comp else None,
                ref_start=ref["start"] if ref else None,
                ref_end=ref["end"] if ref else None,
                comp_start=comp["start"] if comp else None,
                comp_end=comp["end"] if comp else None,
                ref_value=ref["value"] if ref else None,
                comp_value=comp["value"] if comp else None,
            )
        )

    return points


def _daily_kpi_mean(daily: pd.DataFrame) -> Optional[float]:
    if daily is None or daily.empty:
        return None
    return clean_float(pd.to_numeric(daily["value"], errors="coerce").mean())


def get_faixas_horarias_evolucao(
    request: FaixasHorariasRequest,
) -> FaixasHorariasResponse:
    repo = get_repository()

    try:
        df_ref = repo.get_tvs_unicas_period(
            praca=request.praca,
            start=request.filters.ref_start,
            end=request.filters.ref_end,
            dow_idx=request.filters.dow_idx,
            min_start=request.filters.min_start,
            min_end=request.filters.min_end,
        )
        df_comp = repo.get_tvs_unicas_period(
            praca=request.praca,
            start=request.filters.comp_start,
            end=request.filters.comp_end,
            dow_idx=request.filters.dow_idx,
            min_start=request.filters.min_start,
            min_end=request.filters.min_end,
        )

        daily_ref = _build_daily_means(df_ref)
        daily_comp = _build_daily_means(df_comp)
    except Exception as error:
        return FaixasHorariasResponse(
            success=False,
            message=f"Erro ao consultar TVs Unicas na fonte de dados ativa: {error}",
            praca=request.praca,
            filters=request.filters,
            aggregation=request.aggregation,
            kpi=FaixasHorariasKpi(),
            series=[],
        )

    ref_rows = _period_rows(
        daily_ref,
        request.aggregation,
        request.filters.ref_start,
        request.filters.ref_end,
        request.filters.dow_idx,
    )
    comp_rows = _period_rows(
        daily_comp,
        request.aggregation,
        request.filters.comp_start,
        request.filters.comp_end,
        request.filters.dow_idx,
    )
    series = _build_series(ref_rows, comp_rows, request.aggregation)

    has_values = any(
        point.ref_value is not None or point.comp_value is not None
        for point in series
    )

    return FaixasHorariasResponse(
        success=has_values,
        message=(
            "Evolucao por faixa horaria calculada."
            if has_values
            else "Sem dados de TVs Unicas para os filtros selecionados."
        ),
        praca=request.praca,
        filters=request.filters,
        aggregation=request.aggregation,
        kpi=FaixasHorariasKpi(
            ref_mean=_daily_kpi_mean(daily_ref),
            comp_mean=_daily_kpi_mean(daily_comp),
            ref_days=len(daily_ref),
            comp_days=len(daily_comp),
        ),
        series=series,
    )
