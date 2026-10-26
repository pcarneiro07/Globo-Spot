from __future__ import annotations

import datetime as dt
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import DiarioRequest
from app.services import diario_service
from app.services.filters_service import add_time_keys


PROGRAM_WINDOWS = {
    "Bom Dia Cidade": (6 * 60, 7 * 60),
    "EPTV1": (12 * 60, 12 * 60 + 30),
    "Globo Esporte": (12 * 60 + 30, 13 * 60),
    "EPTV2": (18 * 60, 18 * 60 + 30),
    "EP Agro": (8 * 60, 9 * 60),
    "Mais Caminhos": (10 * 60, 11 * 60),
    "Terra da Gente": (14 * 60, 15 * 60),
    "Espia Só": (15 * 60, 16 * 60),
}

JORNALISMO = [
    "Bom Dia Cidade",
    "EPTV1",
    "Globo Esporte",
    "EPTV2",
]


def _request(
    ref_date: dt.date,
    comp_date: dt.date,
    dow_idx: list[int],
    praca: str = "Eptv Campinas",
) -> DiarioRequest:
    return DiarioRequest.model_validate(
        {
            "praca": praca,
            "filters": {
                "ref_start": ref_date.isoformat(),
                "ref_end": ref_date.isoformat(),
                "comp_start": comp_date.isoformat(),
                "comp_end": comp_date.isoformat(),
                "dow_idx": dow_idx,
                "min_start": 4 * 60,
                "min_end": 23 * 60 + 59,
            },
        }
    )


def _grade_row(
    date_value: dt.date,
    programa: str,
    praca: str = "Eptv Campinas",
) -> dict:
    normalized_program = diario_service._normalize_program_name(programa)
    start_min, end_min = next(
        (
            window
            for canonical_name, window in PROGRAM_WINDOWS.items()
            if diario_service._normalize_program_name(canonical_name)
            == normalized_program
        ),
        (9 * 60, 10 * 60),
    )
    return {
        "day": date_value.day,
        "month": date_value.month,
        "year": date_value.year,
        "praca": praca,
        "programa": programa,
        "start_min": start_min,
        "end_min": end_min,
        "file": "grade-teste.xlsx",
        "date": date_value,
    }


def _grade(
    entries: list[tuple[dt.date, str, str]],
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            _grade_row(date_value, programa, praca)
            for date_value, programa, praca in entries
        ]
    )


def _spot_period(date_value: dt.date, value: float = 100.0) -> pd.DataFrame:
    rows = []
    for index, (start_min, _) in enumerate(PROGRAM_WINDOWS.values()):
        rows.append(
            {
                "dt": pd.Timestamp(date_value) + pd.Timedelta(minutes=start_min),
                TVS_UNICAS_METRIC_COL: value + index,
            }
        )
    return add_time_keys(pd.DataFrame(rows))


def _charts_for(
    request: DiarioRequest,
    grades: pd.DataFrame,
    ref_value: float = 100.0,
    comp_value: float = 90.0,
):
    with patch(
        "app.services.diario_service._load_spot_periods_for_diario",
        return_value=(
            _spot_period(request.filters.ref_start, ref_value),
            _spot_period(request.filters.comp_start, comp_value),
            None,
        ),
    ), patch(
        "app.services.diario_service.load_grades_for_years",
        return_value=grades,
    ):
        return diario_service.get_diario(request).program_charts


class DiarioEntertainmentChartsTests(unittest.TestCase):
    def test_tuesday_excludes_weekend_entertainment_not_in_filtered_grade(self):
        saturday = dt.date(2026, 9, 19)
        sunday = dt.date(2026, 9, 20)
        tuesday = dt.date(2026, 9, 22)
        previous_tuesday = dt.date(2026, 9, 15)
        grades = _grade(
            [
                *( (tuesday, program, "Eptv Campinas") for program in JORNALISMO ),
                *( (saturday, program, "Eptv Campinas") for program in ["EP AGRO", "MAIS CAMINHOS", "TERRA DA GENTE"] ),
                (sunday, "ESPIA SÓ", "Eptv Campinas"),
            ]
        )

        charts = _charts_for(
            _request(tuesday, previous_tuesday, [1]),
            grades,
        )

        chart_names = {chart.programa for chart in charts}
        self.assertEqual(chart_names, set(JORNALISMO))
        self.assertTrue(
            chart_names.isdisjoint(diario_service.PROGRAMAS_ENTRETENIMENTO)
        )

    def test_saturday_includes_only_entertainment_found_in_reference_grade(self):
        saturday = dt.date(2026, 9, 19)
        previous_saturday = dt.date(2026, 9, 12)
        grades = _grade(
            [
                *( (saturday, program, "Eptv Campinas") for program in JORNALISMO ),
                *( (saturday, program, "Eptv Campinas") for program in ["EP AGRO", "MAIS CAMINHOS", "TERRA DA GENTE"] ),
                *( (previous_saturday, program, "Eptv Campinas") for program in JORNALISMO ),
            ]
        )

        charts = _charts_for(
            _request(saturday, previous_saturday, [5]),
            grades,
        )

        chart_names = {chart.programa for chart in charts}
        self.assertTrue({"EP Agro", "Mais Caminhos", "Terra da Gente"}.issubset(chart_names))
        self.assertNotIn("Espia Só", chart_names)

    def test_sunday_includes_espia_so_only_when_it_exists_in_reference_grade(self):
        sunday = dt.date(2026, 9, 20)
        previous_sunday = dt.date(2026, 9, 13)
        base_entries = [
            *( (sunday, program, "Eptv Campinas") for program in JORNALISMO ),
            *( (previous_sunday, program, "Eptv Campinas") for program in JORNALISMO ),
        ]

        with_espia = _charts_for(
            _request(sunday, previous_sunday, [6]),
            _grade([*base_entries, (sunday, "ESPIA SO", "Eptv Campinas")]),
        )
        without_espia = _charts_for(
            _request(sunday, previous_sunday, [6]),
            _grade(base_entries),
        )

        self.assertIn("Espia Só", {chart.programa for chart in with_espia})
        self.assertNotIn("Espia Só", {chart.programa for chart in without_espia})

    def test_reference_program_remains_when_comparison_has_no_occurrence(self):
        saturday = dt.date(2026, 9, 19)
        previous_saturday = dt.date(2026, 9, 12)
        grades = _grade(
            [
                (saturday, "EP AGRO", "Eptv Campinas"),
                (previous_saturday, "Bom Dia Cidade", "Eptv Campinas"),
            ]
        )

        charts = _charts_for(
            _request(saturday, previous_saturday, [5]),
            grades,
            ref_value=200.0,
        )

        ep_agro = next(chart for chart in charts if chart.programa == "EP Agro")
        self.assertIsNotNone(ep_agro.ref_value)
        self.assertIsNone(ep_agro.comp_value)

    def test_selected_praca_is_not_contaminated_by_another_praca_grade(self):
        saturday = dt.date(2026, 9, 19)
        previous_saturday = dt.date(2026, 9, 12)
        grades = _grade(
            [
                (saturday, "Bom Dia Cidade", "Eptv Campinas"),
                (saturday, "EP AGRO", "Eptv Central"),
                (previous_saturday, "Bom Dia Cidade", "Eptv Campinas"),
            ]
        )

        charts = _charts_for(
            _request(saturday, previous_saturday, [5]),
            grades,
        )

        self.assertNotIn("EP Agro", {chart.programa for chart in charts})

    def test_sul_de_minas_keeps_globo_esporte_exception_and_allows_entertainment(self):
        saturday = dt.date(2026, 9, 19)
        previous_saturday = dt.date(2026, 9, 12)
        grades = _grade(
            [
                (saturday, "Globo Esporte", "Eptv Sul De Minas"),
                (saturday, "EP AGRO", "Eptv Sul De Minas"),
                (previous_saturday, "Bom Dia Cidade", "Eptv Sul De Minas"),
            ]
        )

        charts = _charts_for(
            _request(
                saturday,
                previous_saturday,
                [5],
                praca="Eptv Sul De Minas",
            ),
            grades,
        )

        chart_names = {chart.programa for chart in charts}
        self.assertNotIn("Globo Esporte", chart_names)
        self.assertIn("EP Agro", chart_names)

    def test_eight_candidate_charts_keep_spot_query_count_constant(self):
        saturday = dt.date(2026, 9, 19)
        previous_saturday = dt.date(2026, 9, 12)
        request = _request(saturday, previous_saturday, [5])
        grades = _grade(
            [
                *( (saturday, program, "Eptv Campinas") for program in diario_service.DIARIO_TARGET_PROGRAMS ),
                (previous_saturday, "Bom Dia Cidade", "Eptv Campinas"),
            ]
        )
        repository = Mock()
        repository.get_tvs_unicas_period.side_effect = [
            _spot_period(saturday),
            _spot_period(previous_saturday),
        ]

        with patch(
            "app.services.diario_service.get_repository",
            return_value=repository,
        ), patch(
            "app.services.diario_service.load_grades_for_years",
            return_value=grades,
        ) as load_grades:
            response = diario_service.get_diario(request)

        self.assertEqual(len(response.program_charts), 8)
        self.assertEqual(repository.get_tvs_unicas_period.call_count, 2)
        self.assertEqual(load_grades.call_count, 1)


if __name__ == "__main__":
    unittest.main()
