from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.core.config import Settings
from app.repositories.csv_repository import CsvRepository
from app.repositories.factory import clear_repository_cache, get_repository
from app.repositories.synapse_repository import SynapseRepository
from app.services import grades_service, totais_service
from main import app


class FactoryAndContractTests(unittest.TestCase):
    def tearDown(self):
        clear_repository_cache()

    def test_factory_selects_csv(self):
        clear_repository_cache()
        with patch("app.repositories.factory.get_settings", return_value=SimpleNamespace(use_synapse=False)):
            self.assertIsInstance(get_repository(), CsvRepository)

    def test_factory_selects_synapse_without_opening_connection(self):
        clear_repository_cache()
        settings = SimpleNamespace(use_synapse=True, SYNAPSE_STD_SCHEMA="std")
        with patch("app.repositories.factory.get_settings", return_value=settings), patch(
            "app.repositories.synapse_repository.get_settings", return_value=settings
        ):
            self.assertIsInstance(get_repository(), SynapseRepository)

    def test_invalid_backend_does_not_fallback_to_csv(self):
        settings = Settings(_env_file=None, GLOBOSPOT_DATA_BACKEND="invalido")
        with self.assertRaises(ValueError):
            _ = settings.data_backend_normalized

    def test_totais_does_not_fallback_when_method_is_missing(self):
        with patch("app.services.totais_service.get_repository", return_value=object()):
            with self.assertRaises(AttributeError):
                totais_service._prepare_totais_praca("Eptv Campinas")

    def test_grades_does_not_fallback_when_method_is_missing(self):
        with patch("app.repositories.factory.get_repository", return_value=object()):
            with self.assertRaises(AttributeError):
                grades_service.load_grades_for_years([2026])

    def test_existing_endpoint_contracts_are_preserved(self):
        schema = app.openapi()
        expected_paths = {
            "/api/health",
            "/api/status/data-availability",
            "/api/status/masters",
            "/api/pracas",
            "/api/unicas/comparacao",
            "/api/totais/mensal",
            "/api/totais/semanal",
            "/api/programas/disponiveis",
            "/api/programas/analise",
            "/api/diario",
            "/api/praca-caderno/disponibilidade",
            "/api/praca-caderno/comparacao",
            "/api/importacao/preview",
            "/api/importacao/check-duplicates",
            "/api/importacao/commit",
            "/api/faixas-horarias/evolucao",
        }
        self.assertTrue(expected_paths.issubset(schema["paths"].keys()))

        components = schema["components"]["schemas"]
        preview_props = components["ImportPreviewResponse"]["properties"]
        duplicate_props = components["DuplicateCheckResponse"]["properties"]
        commit_props = components["ImportCommitResponse"]["properties"]
        self.assertTrue({"success", "message", "summary", "preview"}.issubset(preview_props))
        self.assertTrue(
            {"total_rows", "duplicated_rows", "new_rows", "duplicated_by_praca", "sample"}.issubset(
                duplicate_props
            )
        )
        self.assertTrue({"success", "message", "kind", "replaced_duplicates", "results"}.issubset(commit_props))


if __name__ == "__main__":
    unittest.main()
