from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings
from app.core.schemas import ImportKind
from app.repositories.csv_repository import clear_csv_repository_cache
from app.repositories.factory import clear_repository_cache
from app.routers.importacao import (
    _load_pending_upload,
    _read_upload_files,
    _save_pending_upload,
    _token_paths,
    cleanup_expired_uploads,
    importacao_commit,
)
from app.services.importacao_service import ImportSourceFile, parse_upload_bytes


class UploadTokenTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = Path(__file__).resolve().parent / "runtime" / f"t_{uuid.uuid4().hex[:8]}"
        self.data_dir.mkdir(parents=True, exist_ok=False)
        self.env = patch.dict(
            os.environ,
            {
                "GLOBOSPOT_DATA_BACKEND": "csv",
                "GLOBOSPOT_DATA_DIR": str(self.data_dir),
                "GLOBOSPOT_IMPORT_UPLOAD_TTL_MINUTES": "60",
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
    def normalized():
        content = b"""dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,10
"""
        return parse_upload_bytes(
            ImportKind.spot,
            [ImportSourceFile("entrada.csv", content)],
        )

    def test_successful_commit_consumes_token(self):
        token, _ = _save_pending_upload(self.normalized())
        response = importacao_commit(ImportKind.spot, token, False)
        self.assertTrue(response.success)
        with self.assertRaises(HTTPException) as caught:
            _load_pending_upload(token, ImportKind.spot)
        self.assertEqual(caught.exception.status_code, 404)

    def test_expired_tokens_are_removed(self):
        token, _ = _save_pending_upload(self.normalized())
        data_path, metadata_path = _token_paths(token)
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        self.assertEqual(cleanup_expired_uploads(), 1)
        self.assertFalse(data_path.exists())
        self.assertFalse(metadata_path.exists())

    def test_configured_upload_limit_is_enforced(self):
        upload = UploadFile(filename="grande.csv", file=io.BytesIO(b"x" * (1024 * 1024 + 1)))
        with patch(
            "app.routers.importacao.get_settings",
            return_value=SimpleNamespace(MAX_UPLOAD_MB=1),
        ):
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(_read_upload_files([upload]))
        self.assertEqual(caught.exception.status_code, 413)


if __name__ == "__main__":
    unittest.main()
