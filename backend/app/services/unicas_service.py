# backend/app/services/unicas_service.py

import numpy as np
import pandas as pd

from app.core.schemas import (
    UnicasComparisonRequest,
    UnicasComparisonResponse,
)
from app.repositories.factory import get_repository
from app.services.filters_service import (
    build_curve_points,
    build_kpi_comparison,
)


def _empty_curve() -> pd.Series:
    return pd.Series(dtype=float)


def get_unicas_comparison(request: UnicasComparisonRequest) -> UnicasComparisonResponse:
    """
    Comparação de TVs Únicas.

    Fonte ativa:
    - GLOBOSPOT_DATA_BACKEND=csv:
        usa CSVs locais.
    - GLOBOSPOT_DATA_BACKEND=synapse:
        usa Azure Synapse via queries filtradas.

    Correção:
    - a curva agora sempre respeita min_start/min_end;
    - isso evita o eixo/trilho parar às 13h quando a base tem dados só até 12:59.
    """
    repo = get_repository()

    try:
        m_ref, curve_ref = repo.get_tvs_unicas_curve_and_mean(
            praca=request.praca,
            start=request.filters.ref_start,
            end=request.filters.ref_end,
            dow_idx=request.filters.dow_idx,
            min_start=request.filters.min_start,
            min_end=request.filters.min_end,
        )

        m_comp, curve_comp = repo.get_tvs_unicas_curve_and_mean(
            praca=request.praca,
            start=request.filters.comp_start,
            end=request.filters.comp_end,
            dow_idx=request.filters.dow_idx,
            min_start=request.filters.min_start,
            min_end=request.filters.min_end,
        )

    except Exception as error:
        return UnicasComparisonResponse(
            success=False,
            message=f"Erro ao consultar TVs Únicas na fonte de dados ativa: {error}",
            praca=request.praca,
            filters=request.filters,
            kpi=build_kpi_comparison(None, None),
            curve=[],
        )

    if curve_ref is None:
        curve_ref = _empty_curve()

    if curve_comp is None:
        curve_comp = _empty_curve()

    ref_empty = curve_ref.empty
    comp_empty = curve_comp.empty

    if ref_empty and comp_empty:
        return UnicasComparisonResponse(
            success=False,
            message="Sem dados de TVs Únicas para os filtros selecionados.",
            praca=request.praca,
            filters=request.filters,
            kpi=build_kpi_comparison(None, None),
            curve=build_curve_points(
                curve_ref,
                curve_comp,
                request.filters.min_start,
                request.filters.min_end,
            ),
        )

    m_ref_value = float(m_ref) if m_ref is not None and not pd.isna(m_ref) else np.nan
    m_comp_value = float(m_comp) if m_comp is not None and not pd.isna(m_comp) else np.nan

    return UnicasComparisonResponse(
        success=True,
        message="Comparação de TVs Únicas calculada.",
        praca=request.praca,
        filters=request.filters,
        kpi=build_kpi_comparison(m_ref_value, m_comp_value),
        curve=build_curve_points(
            curve_ref,
            curve_comp,
            request.filters.min_start,
            request.filters.min_end,
        ),
    )