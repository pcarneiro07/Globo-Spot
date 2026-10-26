# backend/app/services/programas_service.py

import numpy as np
import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import (
    ProgramCard,
    ProgramWindow,
    ProgramasAnalysisResponse,
    ProgramasAvailableResponse,
    ProgramasRequest,
)
from app.repositories.factory import get_repository
from app.services.filters_service import (
    add_time_keys,
    agg_curve,
    build_curve_points,
    build_kpi_comparison,
)
from app.services.grades_service import (
    apply_grade_filters,
    avg_window_from_grade,
    build_program_color_map_for_praca,
    load_grades_for_years,
)
from app.services.parsing_service import clean_float, min_to_hhmm, safe_pct


def program_mean_by_day(
    df_period: pd.DataFrame,
    occ: pd.DataFrame,
    metric_col: str = TVS_UNICAS_METRIC_COL,
) -> tuple[float, pd.DataFrame]:
    """
    Calcula a média por ocorrência de programa.

    Lógica preservada:
    - usa as ocorrências da grade;
    - para cada ocorrência, pega os minutos entre start_min e end_min;
    - depois tira a média das ocorrências.
    """
    if df_period is None or df_period.empty or occ is None or occ.empty:
        details = pd.DataFrame(columns=["date", "start_min", "end_min", "n_minutos", "mean"])
        return np.nan, details

    occ2 = occ[["date", "start_min", "end_min"]].copy()
    occ2["date"] = pd.to_datetime(occ2["date"], errors="coerce").dt.date
    occ2["start_min"] = pd.to_numeric(occ2["start_min"], errors="coerce")
    occ2["end_min"] = pd.to_numeric(occ2["end_min"], errors="coerce")
    occ2 = occ2.dropna(subset=["date", "start_min", "end_min"])

    if occ2.empty:
        details = pd.DataFrame(columns=["date", "start_min", "end_min", "n_minutos", "mean"])
        return np.nan, details

    rows = []

    for _, row in occ2.iterrows():
        d = row["date"]
        a = int(row["start_min"])
        b = int(row["end_min"])

        lo = min(a, b)
        hi = max(a, b)

        df_d = df_period[df_period["_date"] == d]

        if df_d.empty:
            rows.append(
                {
                    "date": d,
                    "start_min": lo,
                    "end_min": hi,
                    "n_minutos": 0,
                    "mean": np.nan,
                }
            )
            continue

        tmp = df_d[
            (df_d["_minute_of_day"] >= lo)
            & (df_d["_minute_of_day"] <= hi)
        ]

        if tmp.empty:
            rows.append(
                {
                    "date": d,
                    "start_min": lo,
                    "end_min": hi,
                    "n_minutos": 0,
                    "mean": np.nan,
                }
            )
            continue

        rows.append(
            {
                "date": d,
                "start_min": lo,
                "end_min": hi,
                "n_minutos": int(len(tmp)),
                "mean": float(tmp[metric_col].mean()),
            }
        )

    details = pd.DataFrame(rows).sort_values(["date", "start_min", "end_min"])
    mean_period = float(details["mean"].mean()) if details["mean"].notna().any() else np.nan

    return mean_period, details


def _years_try_from_filters(filters) -> list[int]:
    years = []

    for y in [
        int(filters.ref_start.year),
        int(filters.ref_end.year),
        int(filters.comp_start.year),
        int(filters.comp_end.year),
    ]:
        if y not in years:
            years.append(y)

    return years


def _load_spot_periods_for_programas(request: ProgramasRequest):
    """
    Carrega TVs Únicas já filtradas na fonte ativa.

    CSV:
    - consulta o CsvRepository selecionado pela factory.

    Synapse:
    - query filtrada por praça/data/dia da semana/horário.
    """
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

    except Exception as error:
        return None, None, f"Erro ao consultar TVs Únicas na fonte de dados ativa: {error}"

    if df_ref is None or df_ref.empty:
        return None, None, "Sem dados no período de referência para os filtros selecionados."

    if df_comp is None or df_comp.empty:
        return None, None, "Sem dados no período comparativo para os filtros selecionados."

    df_ref = add_time_keys(df_ref)
    df_comp = add_time_keys(df_comp)

    return df_ref, df_comp, None


def _curve_with_filter_window(
    curve_ref: pd.Series,
    curve_comp: pd.Series,
    request: ProgramasRequest,
):
    """
    Monta a curva respeitando a janela horária do filtro.

    Isso impede que o eixo/trilho pare no último minuto que existe na base,
    por exemplo 12:59, quando o filtro vai até mais tarde.
    """
    return build_curve_points(
        curve_ref,
        curve_comp,
        request.filters.min_start,
        request.filters.min_end,
    )


def get_programas_available(request: ProgramasRequest) -> ProgramasAvailableResponse:
    """
    Lista programas disponíveis na grade do período de referência.
    """
    years_try = _years_try_from_filters(request.filters)
    df_g = load_grades_for_years(years_try)

    if df_g.empty:
        return ProgramasAvailableResponse(
            success=False,
            message="Não encontrei grades válidas para a fonte de dados ativa.",
            praca=request.praca,
            filters=request.filters,
            programas=[],
        )

    ref_a = pd.to_datetime(request.filters.ref_start).date()
    ref_b = pd.to_datetime(request.filters.ref_end).date()

    g_ref = apply_grade_filters(
        df_g=df_g,
        praca=request.praca,
        start_date=ref_a,
        end_date=ref_b,
        dow_idx=request.filters.dow_idx,
        min_start=request.filters.min_start,
        min_end=request.filters.min_end,
    )

    if g_ref.empty:
        return ProgramasAvailableResponse(
            success=True,
            message="Não há programas na grade dentro dos filtros selecionados.",
            praca=request.praca,
            filters=request.filters,
            programas=[],
        )

    programas = sorted(g_ref["programa"].dropna().astype(str).unique().tolist())

    return ProgramasAvailableResponse(
        success=True,
        message="Programas disponíveis calculados.",
        praca=request.praca,
        filters=request.filters,
        programas=programas,
    )


def get_programas_analysis(request: ProgramasRequest) -> ProgramasAnalysisResponse:
    """
    Análise de programas.

    Regras preservadas:
    - Programas vêm da grade filtrada no período de referência.
    - Faixa plotada = média simples de start_min/end_min válidos.
    - Uma janela média por programa selecionado.
    - Não segmenta overnight.
    - Não recorta a janela média do programa pelo filtro horário.

    Correção:
    - a curva devolvida respeita min_start/min_end;
    - o trilho não deve mais parar às 13h quando não há TVs Únicas após 12:59.
    """
    df_ref, df_comp, err = _load_spot_periods_for_programas(request)

    if err:
        return ProgramasAnalysisResponse(
            success=False,
            message=err,
            praca=request.praca,
            filters=request.filters,
            kpi_praca=build_kpi_comparison(None, None),
            curve=build_curve_points(
                pd.Series(dtype=float),
                pd.Series(dtype=float),
                request.filters.min_start,
                request.filters.min_end,
            ),
            selected_windows=[],
            cards=[],
        )

    if df_ref.empty or df_comp.empty:
        return ProgramasAnalysisResponse(
            success=False,
            message="Sem dados suficientes após aplicar filtros globais para esta praça.",
            praca=request.praca,
            filters=request.filters,
            kpi_praca=build_kpi_comparison(None, None),
            curve=build_curve_points(
                pd.Series(dtype=float),
                pd.Series(dtype=float),
                request.filters.min_start,
                request.filters.min_end,
            ),
            selected_windows=[],
            cards=[],
        )

    years_try = _years_try_from_filters(request.filters)
    df_g = load_grades_for_years(years_try)

    curve_ref = agg_curve(df_ref, TVS_UNICAS_METRIC_COL)
    curve_comp = agg_curve(df_comp, TVS_UNICAS_METRIC_COL)

    m_ref_praca = float(df_ref[TVS_UNICAS_METRIC_COL].mean()) if not df_ref.empty else np.nan
    m_comp_praca = float(df_comp[TVS_UNICAS_METRIC_COL].mean()) if not df_comp.empty else np.nan

    if df_g.empty:
        return ProgramasAnalysisResponse(
            success=False,
            message="Não encontrei grades válidas para a fonte de dados ativa.",
            praca=request.praca,
            filters=request.filters,
            kpi_praca=build_kpi_comparison(m_ref_praca, m_comp_praca),
            curve=_curve_with_filter_window(curve_ref, curve_comp, request),
            selected_windows=[],
            cards=[],
        )

    ref_a = pd.to_datetime(request.filters.ref_start).date()
    ref_b = pd.to_datetime(request.filters.ref_end).date()
    comp_a = pd.to_datetime(request.filters.comp_start).date()
    comp_b = pd.to_datetime(request.filters.comp_end).date()

    g_ref = apply_grade_filters(
        df_g=df_g,
        praca=request.praca,
        start_date=ref_a,
        end_date=ref_b,
        dow_idx=request.filters.dow_idx,
        min_start=request.filters.min_start,
        min_end=request.filters.min_end,
    )

    g_comp = apply_grade_filters(
        df_g=df_g,
        praca=request.praca,
        start_date=comp_a,
        end_date=comp_b,
        dow_idx=request.filters.dow_idx,
        min_start=request.filters.min_start,
        min_end=request.filters.min_end,
    )

    selected = request.programas or []

    base_key = request.praca.replace("Eptv ", "").strip()
    color_map = build_program_color_map_for_praca(base_key)

    selected_windows: list[ProgramWindow] = []
    cards: list[ProgramCard] = []

    for prog in selected:
        g_ref_prog = g_ref[g_ref["programa"] == prog].copy()

        if g_ref_prog.empty:
            continue

        w_ref = avg_window_from_grade(g_ref_prog)

        if not w_ref:
            continue

        start_min, end_min = w_ref
        start_min = int(start_min)
        end_min = int(end_min)

        color = color_map.get(str(prog))

        selected_windows.append(
            ProgramWindow(
                programa=str(prog),
                start_min=start_min,
                end_min=end_min,
                start_label=min_to_hhmm(start_min),
                end_label=min_to_hhmm(end_min),
                color=color,
            )
        )

        occ_ref = g_ref_prog[["date", "start_min", "end_min"]].copy()
        occ_comp = pd.DataFrame(columns=["date", "start_min", "end_min"])

        if g_comp is not None and not g_comp.empty:
            g_comp_prog = g_comp[g_comp["programa"] == prog].copy()

            if not g_comp_prog.empty:
                occ_comp = g_comp_prog[["date", "start_min", "end_min"]].copy()

        m_ref, details_ref = program_mean_by_day(
            df_period=df_ref,
            occ=occ_ref,
            metric_col=TVS_UNICAS_METRIC_COL,
        )

        m_comp, details_comp = program_mean_by_day(
            df_period=df_comp,
            occ=occ_comp,
            metric_col=TVS_UNICAS_METRIC_COL,
        )

        delta_abs = m_ref - m_comp if pd.notna(m_ref) and pd.notna(m_comp) else np.nan
        delta_pct = safe_pct(delta_abs, m_comp)

        cards.append(
            ProgramCard(
                programa=str(prog),
                start_min=start_min,
                end_min=end_min,
                label=f"{min_to_hhmm(start_min)}–{min_to_hhmm(end_min)}",
                ref_value=clean_float(m_ref),
                comp_value=clean_float(m_comp),
                delta_abs=clean_float(delta_abs),
                delta_pct=clean_float(delta_pct),
                qtd_dias_ref=int(details_ref["date"].nunique()) if not details_ref.empty else 0,
                qtd_dias_comp=int(details_comp["date"].nunique()) if not details_comp.empty else 0,
            )
        )

    return ProgramasAnalysisResponse(
        success=True,
        message="Análise de programas calculada.",
        praca=request.praca,
        filters=request.filters,
        kpi_praca=build_kpi_comparison(m_ref_praca, m_comp_praca),
        curve=_curve_with_filter_window(curve_ref, curve_comp, request),
        selected_windows=selected_windows,
        cards=cards,
    )
