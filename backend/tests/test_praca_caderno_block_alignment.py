from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import Mock, patch

import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import CadernoFilters
from app.services.praca_caderno_service import (
    _aggregate_spot_blocks,
    _block_label,
    _block_starts,
    _load_spot_caderno_period,
)


class PracaCadernoBlockAlignmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.filters = CadernoFilters(
            ref_start=date(2026, 7, 1),
            ref_end=date(2026, 7, 1),
            comp_start=date(2026, 7, 1),
            comp_end=date(2026, 7, 1),
            dow_idx=[2],
            min_start=7 * 60 + 30,
            min_end=8 * 60 + 30,
        )

    def test_selected_range_uses_block_starts_and_labels(self) -> None:
        starts = _block_starts(self.filters.min_start, self.filters.min_end)

        self.assertEqual(starts, [450, 465, 480, 495, 510])
        self.assertEqual(_block_label(starts[0]), "07:30–07:44")
        self.assertEqual(_block_label(starts[-1]), "08:30–08:44")

    def test_spot_load_includes_every_minute_of_last_selected_block(self) -> None:
        minutes = list(range(7 * 60 + 30, 8 * 60 + 45))
        raw = pd.DataFrame(
            {
                "dt": [
                    pd.Timestamp("2026-07-01") + pd.Timedelta(minute, unit="m")
                    for minute in minutes
                ],
                TVS_UNICAS_METRIC_COL: minutes,
            }
        )
        repository = Mock()
        repository.get_tvs_unicas_period.return_value = raw

        with patch(
            "app.services.praca_caderno_service.get_repository",
            return_value=repository,
        ):
            loaded = _load_spot_caderno_period(
                "Eptv Campinas",
                date(2026, 7, 1),
                date(2026, 7, 1),
                self.filters,
            )

        self.assertEqual(int(loaded["caderno_minute"].min()), 450)
        self.assertEqual(int(loaded["caderno_minute"].max()), 524)

        blocks = _aggregate_spot_blocks(
            loaded,
            self.filters.min_start,
            self.filters.min_end,
        )
        self.assertEqual(float(blocks.loc[510]), sum(range(510, 525)) / 15)


if __name__ == "__main__":
    unittest.main()
