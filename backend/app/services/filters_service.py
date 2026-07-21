# backend/app/services/filters_service.py

from typing import List, Optional

import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import KpiComparison, TimeSeriesPoint, UnicasFilters
from app.services.parsing_service import clean_float, min_to_hhmm, safe_pct


def add_time_keys(df: pd.DataFrame) -> pd.DataFrame:
    """
    Adiciona colunas auxiliares de tempo.

    Espera uma coluna:
    - dt

    Cria:
    - _dt
    - _minute_of_day
    - _dow
    - _date
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=list(getattr(df, "columns", [])) + ["_dt", "_minute_of_day", "_dow", "_date"])

    out = df.copy()

    out["_dt"] = pd.to_datetime(out["dt"], errors="coerce")
    out = out.dropna(subset=["_dt"])

    out["_minute_of_day"] = out["_dt"].dt.hour * 60 + out["_dt"].dt.minute
    out["_dow"] = out["_dt"].dt.dayofweek
    out["_date"] = out["_dt"].dt.date

    return out


def apply_unicas_filters(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    dow_idx: List[int],
    min_start: Optional[int],
    min_end: Optional[int],
) -> pd.DataFrame:
    """
    Aplica filtros de período, dia da semana e janela horária em TVs Únicas.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=getattr(df, "columns", []))

    out = df.copy()

    if "_dt" not in out.columns:
        out = add_time_keys(out)

    if start is not None and end is not None:
        a = pd.to_datetime(start)
        b = pd.to_datetime(end) + pd.Timedelta(days=1)
        out = out[(out["_dt"] >= a) & (out["_dt"] < b)]

    if dow_idx:
        out = out[out["_dow"].isin(dow_idx)]

    if min_start is not None:
        out = out[out["_minute_of_day"] >= int(min_start)]

    if min_end is not None:
        out = out[out["_minute_of_day"] <= int(min_end)]

    return out


def apply_filters_from_schema(
    df: pd.DataFrame,
    filters: UnicasFilters,
    period: str,
) -> pd.DataFrame:
    """
    Aplica filtros a partir do schema recebido pela API.

    period:
    - "ref"
    - "comp"
    """
    if period == "ref":
        start = pd.Timestamp(filters.ref_start)
        end = pd.Timestamp(filters.ref_end)
    elif period == "comp":
        start = pd.Timestamp(filters.comp_start)
        end = pd.Timestamp(filters.comp_end)
    else:
        raise ValueError("period deve ser 'ref' ou 'comp'.")

    return apply_unicas_filters(
        df=df,
        start=start,
        end=end,
        dow_idx=filters.dow_idx,
        min_start=filters.min_start,
        min_end=filters.min_end,
    )


def agg_curve(
    df: pd.DataFrame,
    metric_col: str = TVS_UNICAS_METRIC_COL,
) -> pd.Series:
    """
    Agrega a curva média por minuto do dia.
    """
    if df is None or df.empty:
        return pd.Series(dtype=float)

    out = df.copy()

    if "_minute_of_day" not in out.columns:
        out = add_time_keys(out)

    if out.empty or metric_col not in out.columns:
        return pd.Series(dtype=float)

    out[metric_col] = pd.to_numeric(out[metric_col], errors="coerce")
    out = out.dropna(subset=["_minute_of_day", metric_col])

    if out.empty:
        return pd.Series(dtype=float)

    return out.groupby("_minute_of_day")[metric_col].mean().sort_index()


def build_kpi_comparison(
    ref_value: Optional[float],
    comp_value: Optional[float],
) -> KpiComparison:
    """
    Monta o KPI comparativo entre referência e comparação.
    """
    ref = clean_float(ref_value)
    comp = clean_float(comp_value)

    if ref is None or comp is None:
        return KpiComparison(
            ref_value=ref,
            comp_value=comp,
            delta_abs=None,
            delta_pct=None,
        )

    delta_abs = ref - comp
    delta_pct = safe_pct(delta_abs, comp)

    return KpiComparison(
        ref_value=ref,
        comp_value=comp,
        delta_abs=clean_float(delta_abs),
        delta_pct=clean_float(delta_pct),
    )


def build_curve_points(
    curve_ref: pd.Series,
    curve_comp: pd.Series,
    min_start: Optional[int] = None,
    min_end: Optional[int] = None,
) -> list[TimeSeriesPoint]:
    """
    Constrói os pontos da curva de TVs Únicas.

    Correção importante:
    - antes, o eixo era montado apenas com os minutos existentes nas curvas;
    - se o Synapse tivesse dados só até 12:59, o gráfico/trilho parava às 13h;
    - agora, quando min_start/min_end são informados, a função devolve todos
      os minutos da janela filtrada.

    Minutos sem dado recebem valor None.
    Isso mantém o eixo/trilho inteiro, mesmo com a base incompleta.
    """
    if curve_ref is None:
        curve_ref = pd.Series(dtype=float)

    if curve_comp is None:
        curve_comp = pd.Series(dtype=float)

    if min_start is not None and min_end is not None:
        a = int(min_start)
        b = int(min_end)

        if b < a:
            a, b = b, a

        minutes = list(range(a, b + 1))
    else:
        minutes = sorted(list(set(curve_ref.index).union(set(curve_comp.index))))

    points: list[TimeSeriesPoint] = []

    for minute in minutes:
        minute_int = int(minute)

        ref_v = curve_ref.get(minute_int, None)
        comp_v = curve_comp.get(minute_int, None)

        points.append(
            TimeSeriesPoint(
                minute=minute_int,
                label=min_to_hhmm(minute_int),
                ref_value=clean_float(ref_v),
                comp_value=clean_float(comp_v),
            )
        )

    return points