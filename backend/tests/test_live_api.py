from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL


class LiveCsvApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend_dir = Path(__file__).resolve().parents[1]
        cls.data_dir = Path(__file__).resolve().parent / "runtime" / f"l_{uuid.uuid4().hex[:6]}"
        cls.data_dir.mkdir(parents=True, exist_ok=False)
        (cls.data_dir / "grades").mkdir()
        pd.DataFrame(
            {
                "dt": ["2026-05-08 06:00", "2026-05-15 06:00"],
                "praça_identificada": ["Eptv Campinas", "Eptv Campinas"],
                TVS_UNICAS_METRIC_COL: [5, 10],
            }
        ).to_csv(cls.data_dir / "Spot Eptv Campinas Diretoria.csv", index=False, encoding="utf-8")

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        env = os.environ.copy()
        env.update(
            {
                "GLOBOSPOT_DATA_BACKEND": "csv",
                "GLOBOSPOT_DATA_DIR": str(cls.data_dir),
                "GLOBOSPOT_ENABLE_BACKUP_BEFORE_WRITE": "true",
                "GLOBOSPOT_ENABLE_IMPORT_LOG": "true",
            }
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cls.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
            ],
            cwd=cls.backend_dir,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        deadline = time.time() + 30
        while time.time() < deadline:
            if cls.process.poll() is not None:
                raise RuntimeError("O backend de teste encerrou antes do health check.")
            try:
                cls.request("GET", "/api/health")
                break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("Timeout ao iniciar o backend de teste.")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "process", None) is not None:
            cls.process.terminate()
            try:
                cls.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.process.kill()
                cls.process.wait(timeout=5)
        shutil.rmtree(getattr(cls, "data_dir", Path("missing")), ignore_errors=True)

    @classmethod
    def request(cls, method: str, path: str, body: bytes | None = None, headers=None):
        request = urllib.request.Request(
            cls.base_url + path,
            data=body,
            headers=headers or {},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    @classmethod
    def post_json(cls, path: str, payload: dict):
        return cls.request(
            "POST",
            path,
            json.dumps(payload).encode("utf-8"),
            {"Content-Type": "application/json"},
        )

    @classmethod
    def post_form(cls, path: str, fields: dict[str, str], file_content: bytes | None = None):
        boundary = f"----globospot{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                    str(value).encode(),
                    b"\r\n",
                ]
            )
        if file_content is not None:
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    b'Content-Disposition: form-data; name="files"; filename="entrada.csv"\r\n',
                    b"Content-Type: text/csv\r\n\r\n",
                    file_content,
                    b"\r\n",
                ]
            )
        chunks.append(f"--{boundary}--\r\n".encode())
        return cls.request(
            "POST",
            path,
            b"".join(chunks),
            {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def test_full_csv_import_and_filtered_visualization_contract(self):
        status, health = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        status, availability = self.request("GET", "/api/status/data-availability")
        self.assertEqual(status, 200)
        self.assertEqual(availability["backend"], "csv")

        filters = {
            "ref_start": "2026-05-15",
            "ref_end": "2026-05-15",
            "comp_start": "2026-05-08",
            "comp_end": "2026-05-08",
            "dow_idx": [4],
            "min_start": 360,
            "min_end": 361,
        }
        status, before = self.post_json(
            "/api/unicas/comparacao",
            {"praca": "Eptv Campinas", "filters": filters},
        )
        self.assertEqual(status, 200)
        self.assertEqual(before["kpi"]["ref_value"], 10)

        upload = b"""dt_original_format,emissora_bool,qt_unique_devices_spot_por_emissora
2026-05-15 06:00,Eptv Campinas - Estimado,99
2026-05-15 06:01,Eptv Campinas - Estimado,20
2026-05-16 06:00,Eptv Campinas - Estimado,30
2026-05-15 07:00,Eptv Campinas - Estimado,40
2026-05-15 06:02,Desconhecida,50
"""
        status, preview = self.post_form(
            "/api/importacao/preview",
            {"kind": "spot"},
            upload,
        )
        self.assertEqual(status, 200)
        self.assertEqual(preview["summary"]["valid_rows"], 4)
        self.assertEqual(preview["summary"]["rejected_rows"], 1)
        token = preview["upload_token"]

        status, duplicate = self.post_form(
            "/api/importacao/check-duplicates",
            {"kind": "spot", "upload_token": token},
        )
        self.assertEqual(status, 200)
        self.assertEqual(duplicate["master_duplicated_rows"], 1)

        status, blocked = self.post_form(
            "/api/importacao/commit",
            {"kind": "spot", "upload_token": token, "allow_replace": "false"},
        )
        self.assertEqual(status, 200)
        self.assertFalse(blocked["success"])

        status, committed = self.post_form(
            "/api/importacao/commit",
            {"kind": "spot", "upload_token": token, "allow_replace": "true"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(committed["success"])
        self.assertEqual(committed["replaced_rows"], 1)
        self.assertEqual(committed["inserted_rows"], 3)

        status, consumed = self.post_form(
            "/api/importacao/check-duplicates",
            {"kind": "spot", "upload_token": token},
        )
        self.assertEqual(status, 404)
        self.assertIn("não encontrado", consumed["detail"])

        status, after = self.post_json(
            "/api/unicas/comparacao",
            {"praca": "Eptv Campinas", "filters": filters},
        )
        self.assertEqual(status, 200)
        self.assertTrue(after["success"])
        self.assertEqual(after["kpi"]["ref_value"], 59.5)
        points = {point["minute"]: point for point in after["curve"]}
        self.assertEqual(points[360]["ref_value"], 99)
        self.assertEqual(points[361]["ref_value"], 20)

        saturday_filters = dict(filters)
        saturday_filters.update(
            {
                "ref_start": "2026-05-16",
                "ref_end": "2026-05-16",
                "dow_idx": [5],
                "min_start": 360,
                "min_end": 360,
            }
        )
        status, saturday = self.post_json(
            "/api/unicas/comparacao",
            {"praca": "Eptv Campinas", "filters": saturday_filters},
        )
        self.assertEqual(status, 200)
        self.assertEqual(saturday["curve"][0]["ref_value"], 30)


if __name__ == "__main__":
    unittest.main()
