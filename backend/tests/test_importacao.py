from __future__ import annotations

import os
import json
import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.core.config import get_settings
from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import ImportKind
from app.repositories.csv_repository import CsvRepository, clear_csv_repository_cache
from app.repositories.factory import clear_repository_cache
from app.services.importacao_service import (
    ImportCommitContext,
    ImportSourceFile,
    build_duplicate_response,
    commit_import_dataframe,
    parse_upload_bytes,
)
from app.services.masters_service import read_master_spot, write_master_spot


class CsvImportTestCase(unittest.TestCase):
    def setUp(self):
        self.data_dir = Path(__file__).resolve().parent / "runtime" / f"c_{uuid.uuid4().hex[:8]}"
        self.data_dir.mkdir(parents=True, exist_ok=False)
        self.env = patch.dict(
            os.environ,
            {
                "GLOBOSPOT_DATA_BACKEND": "csv",
                "GLOBOSPOT_DATA_DIR": str(self.data_dir),
                "GLOBOSPOT_ENABLE_BACKUP_BEFORE_WRITE": "true",
                "GLOBOSPOT_ENABLE_IMPORT_LOG": "true",
            },
        )
        self.env.start()
        get_settings.cache_clear()
        clear_repository_cache()
        clear_csv_repository_cache()
        get_settings().ensure_runtime_dirs()

    def tearDown(self):
        clear_csv_repository_cache()
        clear_repository_cache()
        get_settings.cache_clear()
        self.env.stop()
        shutil.rmtree(self.data_dir, ignore_errors=True)

    @staticmethod
    def source(name: str, text: str, bom: bool = False) -> ImportSourceFile:
        prefix = "\ufeff" if bom else ""
        return ImportSourceFile(name, (prefix + text).encode("utf-8"))

    @staticmethod
    def master_row(praca: str, dt: str, value: int) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "dt": [pd.Timestamp(dt)],
                "praça_identificada": [praca],
                TVS_UNICAS_METRIC_COL: [value],
            }
        )

    def test_normalizes_four_pracas_and_utf8_bom(self):
        csv_text = """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,  EPTV CAMPINAS - ESTIMADO  ,14341
2026-05-15 06:00,Eptv Ribeirão - Estimado,8973
2026-05-15 06:00,eptv central - estimado,6950
2026-05-15 06:00,Eptv Sul De Minas - Estimado,2462
"""
        result = parse_upload_bytes(ImportKind.spot, [self.source("entrada.csv", csv_text, bom=True)])
        self.assertEqual(result.total_rows, 4)
        self.assertEqual(len(result.dataframe), 4)
        self.assertEqual(result.rejected_rows, [])
        self.assertEqual(
            set(result.dataframe["praça_identificada"]),
            {"Eptv Campinas", "Eptv Ribeirao", "Eptv Central", "Eptv Sul De Minas"},
        )
        self.assertTrue(pd.api.types.is_integer_dtype(result.dataframe[TVS_UNICAS_METRIC_COL]))

    def test_rejects_invalid_date_value_negative_and_unknown_praca(self):
        csv_text = """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
invalida,Eptv Campinas - Estimado,100
2026-05-15 06:01,Eptv Campinas - Estimado,abc
2026-05-15 06:02,Eptv Campinas - Estimado,-1
2026-05-15 06:03,Emissora Desconhecida,10
2026-05-15 06:04,Eptv Central - Estimado,10.5
"""
        result = parse_upload_bytes(ImportKind.spot, [self.source("invalidos.csv", csv_text)])
        self.assertEqual(result.total_rows, 5)
        self.assertEqual(len(result.dataframe), 0)
        self.assertEqual(len(result.rejected_rows), 5)
        reasons = result.rejection_reasons
        self.assertEqual(reasons["data/hora inválida"], 1)
        self.assertEqual(reasons["valor não numérico"], 1)
        self.assertEqual(reasons["valor negativo"], 1)
        self.assertEqual(reasons["praça desconhecida: Emissora Desconhecida"], 1)
        self.assertEqual(reasons["valor deve ser inteiro"], 1)

        response = commit_import_dataframe(
            ImportKind.spot,
            result.dataframe,
            context=ImportCommitContext(
                source_files=result.source_files,
                file_hashes=result.file_hashes,
                rejected_rows=len(result.rejected_rows),
                rejection_reasons=result.rejection_reasons,
                rejected_details=result.rejected_rows,
            ),
        )
        self.assertFalse(response.success)
        logs = list(get_settings().import_logs_dir.glob("*.json"))
        self.assertEqual(len(logs), 1)
        log = json.loads(logs[0].read_text(encoding="utf-8"))
        self.assertEqual(log["status"], "blocked_no_valid_rows")
        self.assertEqual(len(log["rejected_details"]), 5)
        self.assertTrue(all(row["reason"] for row in log["rejected_details"]))

    def test_detects_duplicates_inside_one_and_multiple_files(self):
        file_a = self.source(
            "a.csv",
            """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,10
2026-05-15 06:00,Eptv Campinas - Estimado,11
""",
        )
        file_b = self.source(
            "b.csv",
            """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,12
""",
        )
        result = parse_upload_bytes(ImportKind.spot, [file_a, file_b])
        duplicate = build_duplicate_response(ImportKind.spot, result.dataframe)
        self.assertEqual(duplicate.internal_duplicated_rows, 2)
        self.assertEqual(duplicate.master_duplicated_rows, 0)
        self.assertEqual(duplicate.conflicting_keys, 1)
        self.assertEqual(duplicate.sample[0].new, 12)
        self.assertEqual(duplicate.sample[0].conflict_type, "internal")

    def test_master_conflict_block_and_replace(self):
        write_master_spot(
            "Eptv Campinas",
            self.master_row("Eptv Campinas", "2026-05-15 06:00", 10),
            create_backup=False,
        )
        upload = self.source(
            "novo.csv",
            """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,99
2026-05-15 06:01,Eptv Campinas - Estimado,20
""",
        )
        result = parse_upload_bytes(ImportKind.spot, [upload])
        duplicate = build_duplicate_response(ImportKind.spot, result.dataframe)
        self.assertEqual(duplicate.master_duplicated_rows, 1)
        self.assertEqual(duplicate.sample[0].old, 10)
        self.assertEqual(duplicate.sample[0].new, 99)

        blocked = commit_import_dataframe(ImportKind.spot, result.dataframe, allow_replace=False)
        self.assertFalse(blocked.success)
        self.assertEqual(read_master_spot("Eptv Campinas")[TVS_UNICAS_METRIC_COL].tolist(), [10])

        committed = commit_import_dataframe(
            ImportKind.spot,
            result.dataframe,
            allow_replace=True,
            context=ImportCommitContext(source_files=["novo.csv"], file_hashes=result.file_hashes),
        )
        self.assertTrue(committed.success)
        self.assertEqual(committed.inserted_rows, 1)
        self.assertEqual(committed.replaced_rows, 1)
        master = read_master_spot("Eptv Campinas")
        self.assertFalse(master.duplicated(subset=["dt"]).any())
        values = master.set_index("dt")[TVS_UNICAS_METRIC_COL]
        self.assertEqual(int(values.loc[pd.Timestamp("2026-05-15 06:00")]), 99)

    def test_last_upload_value_wins_with_allow_replace(self):
        upload = self.source(
            "duplicado.csv",
            """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,10
2026-05-15 06:00,Eptv Campinas - Estimado,25
""",
        )
        result = parse_upload_bytes(ImportKind.spot, [upload])
        response = commit_import_dataframe(ImportKind.spot, result.dataframe, allow_replace=True)
        self.assertTrue(response.success)
        master = read_master_spot("Eptv Campinas")
        self.assertEqual(len(master), 1)
        self.assertEqual(int(master.iloc[0][TVS_UNICAS_METRIC_COL]), 25)

    def test_every_upload_value_wins_when_many_master_rows_conflict(self):
        minutes = pd.date_range("2026-08-06 11:45", periods=180, freq="min")
        old_values = pd.Series(range(10_000, 10_000 + len(minutes)), dtype="int64")
        new_values = pd.Series(range(20_000, 20_000 + len(minutes)), dtype="int64")
        master = pd.DataFrame(
            {
                "dt": minutes,
                "pra\u00e7a_identificada": "Eptv Central",
                TVS_UNICAS_METRIC_COL: old_values,
            }
        )
        upload = master.copy()
        upload[TVS_UNICAS_METRIC_COL] = new_values
        write_master_spot("Eptv Central", master, create_backup=False)

        response = commit_import_dataframe(ImportKind.spot, upload, allow_replace=True)

        self.assertTrue(response.success)
        written = read_master_spot("Eptv Central").sort_values("dt")
        self.assertEqual(written[TVS_UNICAS_METRIC_COL].astype(int).tolist(), new_values.tolist())

    def test_multi_praca_failure_rolls_back_every_master(self):
        for praca, value in (("Eptv Campinas", 10), ("Eptv Central", 20)):
            write_master_spot(
                praca,
                self.master_row(praca, "2026-05-15 06:00", value),
                create_backup=False,
            )
        before = {
            praca: Path(get_settings().resolved_data_dir / f"Spot {praca} Diretoria.csv").read_bytes()
            for praca in ("Eptv Campinas", "Eptv Central")
        }
        upload = self.source(
            "duas_pracas.csv",
            """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:01,Eptv Campinas - Estimado,11
2026-05-15 06:01,Eptv Central - Estimado,21
""",
        )
        result = parse_upload_bytes(ImportKind.spot, [upload])

        from app.services import importacao_service

        original_write = importacao_service.write_master_spot
        calls = 0

        def flaky_write(praca, frame, create_backup=True):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("falha simulada")
            return original_write(praca, frame, create_backup=create_backup)

        with patch("app.services.importacao_service.write_master_spot", side_effect=flaky_write):
            response = commit_import_dataframe(ImportKind.spot, result.dataframe, allow_replace=False)

        self.assertFalse(response.success)
        self.assertTrue(response.rolled_back)
        for praca in before:
            target = get_settings().resolved_data_dir / f"Spot {praca} Diretoria.csv"
            self.assertEqual(target.read_bytes(), before[praca])

    def test_commit_invalidates_csv_cache_and_repository_reads_new_data(self):
        write_master_spot(
            "Eptv Campinas",
            self.master_row("Eptv Campinas", "2026-05-15 06:00", 10),
            create_backup=False,
        )
        repo = CsvRepository()
        first = repo.get_tvs_unicas_period(
            "Eptv Campinas",
            pd.Timestamp("2026-05-15").date(),
            pd.Timestamp("2026-05-15").date(),
            [4],
            360,
            360,
        )
        self.assertEqual(int(first.iloc[0][TVS_UNICAS_METRIC_COL]), 10)

        result = parse_upload_bytes(
            ImportKind.spot,
            [
                self.source(
                    "cache.csv",
                    """dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,50
""",
                )
            ],
        )
        response = commit_import_dataframe(ImportKind.spot, result.dataframe, allow_replace=True)
        self.assertTrue(response.success)
        second = repo.get_tvs_unicas_period(
            "Eptv Campinas",
            pd.Timestamp("2026-05-15").date(),
            pd.Timestamp("2026-05-15").date(),
            [4],
            360,
            360,
        )
        self.assertEqual(int(second.iloc[0][TVS_UNICAS_METRIC_COL]), 50)


if __name__ == "__main__":
    unittest.main()
