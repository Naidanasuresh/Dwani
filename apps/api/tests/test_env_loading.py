from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

import main


class EnvLoadingTests(unittest.TestCase):
    def test_loads_env_file_without_overriding_existing_process_vars(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(
                "SARVAM_API_KEY=from_dotenv_secret\n"
                "CLOUD_ASR_ENABLED=true\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"CLOUD_ASR_ENABLED": "false"}, clear=True):
                loaded = main.load_local_env(env_file)
                self.assertTrue(loaded)
                self.assertEqual(os.environ.get("SARVAM_API_KEY"), "from_dotenv_secret")
                # Existing process/Docker environment variable must take precedence.
                self.assertEqual(os.environ.get("CLOUD_ASR_ENABLED"), "false")

    def test_missing_env_file_is_safe_noop(self) -> None:
        missing = Path(tempfile.gettempdir()) / "nonexistent_dwani_env_file_12345"
        self.assertFalse(main.load_local_env(missing))

    def test_sarvam_key_never_appears_in_provider_error_response(self) -> None:
        secret = "sk_test_never_leak_99999"
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(f"SARVAM_API_KEY={secret}\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                main.load_local_env(env_file)
                import asyncio
                from sarvam_provider import SarvamProvider, SarvamProviderError
                from tests.test_sarvam_provider import make_wav

                async def run_check():
                    async with httpx.AsyncClient(
                        transport=httpx.MockTransport(lambda _: httpx.Response(401))
                    ) as client:
                        with self.assertRaises(SarvamProviderError) as raised:
                            await SarvamProvider().transcribe(
                                client, make_wav(), "te-IN", "translit"
                            )
                        self.assertNotIn(secret, raised.exception.message)

                asyncio.run(run_check())


if __name__ == "__main__":
    unittest.main()
