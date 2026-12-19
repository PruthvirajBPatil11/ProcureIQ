from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from procure_iq.agents.live_feed.credentials import provider_credentials
from procure_iq.agents.live_feed.contracts import load_settings
from procure_iq.agents.live_feed.ingest import poll
from procure_iq.agents.live_feed.launcher import commands, launch
from procure_iq.core.cli import main

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "configs/live_events.yaml"


class CredentialTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / ".env"

    def test_dotenv_bom_quotes_and_unrelated_keys(self):
        self.path.write_bytes(b'\xef\xbb\xbf# local only\r\nUNRELATED=ignored\r\n'
                              b'PREDICTHQ_TOKEN="mock-token"\r\nOPEN_METEO_API_KEY=key\r\n')
        self.assertEqual(provider_credentials(self.path, {}),
                         {"PREDICTHQ_TOKEN": "mock-token", "OPEN_METEO_API_KEY": "key"})

    def test_shell_precedence_including_explicit_empty(self):
        self.path.write_text("PREDICTHQ_TOKEN=mock-local\nOPEN_METEO_API_KEY=mock-key\n")
        self.assertEqual(provider_credentials(self.path, {"PREDICTHQ_TOKEN": ""}),
                         {"PREDICTHQ_TOKEN": "", "OPEN_METEO_API_KEY": "mock-key"})

    def test_missing_file_returns_environment_only(self):
        self.assertEqual(provider_credentials(self.path, {"PREDICTHQ_TOKEN": "mock-env", "X": "y"}),
                         {"PREDICTHQ_TOKEN": "mock-env"})

    def test_duplicate_bad_encoding_and_size_redacted(self):
        for raw in (b"PREDICTHQ_TOKEN=secret-value\nPREDICTHQ_TOKEN=another\n",
                    b'PREDICTHQ_TOKEN="secret-value\n',
                    b"\xffsecret-value", b"secret-value" * 10000):
            with self.subTest(raw_length=len(raw)):
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError) as exc:
                    provider_credentials(self.path, {})
                self.assertNotIn("secret-value", str(exc.exception))

    def test_poll_uses_project_dotenv_without_mutating_environment(self):
        self.path.write_text("PREDICTHQ_TOKEN=mock-private-token\n")
        old = Path.cwd()
        try:
            os.chdir(self.path.parent)
            with patch.dict(os.environ, {}, clear=True):
                request = Mock(return_value={"results": [], "count": 0, "next": None,
                                             "overflow": False})
                result = poll(self.path.parent / "feed.sqlite3", load_settings(SETTINGS),
                              ["Bengaluru"], ["predicthq"], None,
                              clock=lambda: datetime(2026, 12, 19, tzinfo=timezone.utc),
                              request=request)
                self.assertNotIn("PREDICTHQ_TOKEN", os.environ)
                self.assertEqual(result[0]["status"], "ok")
                request.assert_called_once()
                self.assertIn("Bearer mock-private-token", repr(request.call_args))
                self.assertNotIn("mock-private-token", json.dumps(result))
                self.assertNotIn(b"mock-private-token", (self.path.parent / "feed.sqlite3").read_bytes())
        finally:
            os.chdir(old)


class LauncherTests(unittest.TestCase):
    def test_command_construction_is_loopback_and_no_credentials(self):
        api, worker = commands(["Bengaluru", "Mumbai"], ["predicthq"], None, 60, 9000, SETTINGS)
        self.assertIn("127.0.0.1", api)
        self.assertNotIn("--reload", api)
        self.assertIn("fetch-live-events", worker)
        self.assertEqual(worker.count("--city"), 2)
        self.assertIn("60", worker)
        self.assertNotIn("PREDICTHQ_TOKEN", worker)

    def test_cli_defaults_and_validation(self):
        with patch("procure_iq.agents.live_feed.launcher.launch", return_value=0) as run:
            self.assertEqual(main(["serve-live", "--weather-mode", "demo"]), 0)
            self.assertEqual(run.call_args.args[:5],
                             (["Bengaluru"], ["weather", "predicthq"], "demo", 60, 8000))
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["serve-live"]), 2)
                self.assertEqual(main(["serve-live", "--providers", "predicthq",
                                       "--interval-minutes", "1"]), 2)
            self.assertEqual(run.call_count, 1)

    def test_child_failure_stops_other_and_api_env_excludes_keys(self):
        api, worker = Mock(), Mock()
        api.poll.return_value = None
        worker.poll.return_value = 2
        with patch.dict(os.environ, {"PREDICTHQ_TOKEN": "mock-token", "OPEN_METEO_API_KEY": "mock-key"}):
            with patch("procure_iq.agents.live_feed.launcher.subprocess.Popen", side_effect=[api, worker]) as spawn:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(launch(["Bengaluru"], ["predicthq"], None, 60, 8000, SETTINGS), 2)
                api_env = spawn.call_args_list[0].kwargs["env"]
                self.assertNotIn("PREDICTHQ_TOKEN", api_env)
                self.assertNotIn("OPEN_METEO_API_KEY", api_env)
                self.assertEqual(spawn.call_args_list[1].kwargs, {})
        api.terminate.assert_called_once()
        api.wait.assert_called_once_with(timeout=5)
        worker.terminate.assert_not_called()

    def test_secured_launcher_sets_required_mode_only_on_api(self):
        api, worker = Mock(), Mock()
        api.poll.return_value = None
        worker.poll.return_value = 2
        with patch.dict(os.environ, {"PREDICTHQ_TOKEN": "mock-token"}):
            with patch("procure_iq.agents.live_feed.launcher.subprocess.Popen", side_effect=[api, worker]) as spawn:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(launch(["Bengaluru"], ["predicthq"], None, 60, 8000, SETTINGS, secure=True), 2)
                api_env = spawn.call_args_list[0].kwargs["env"]
                self.assertEqual(api_env["PROCURE_IQ_AUTH_MODE"],"required")
                self.assertNotIn("PREDICTHQ_TOKEN",api_env)
                self.assertEqual(spawn.call_args_list[1].kwargs,{})

    def test_interrupt_stops_both(self):
        api, worker = Mock(), Mock()
        api.poll.return_value = worker.poll.return_value = None
        with patch("procure_iq.agents.live_feed.launcher.subprocess.Popen", side_effect=[api, worker]):
            with patch("procure_iq.agents.live_feed.launcher.time.sleep", side_effect=KeyboardInterrupt):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(launch(["Bengaluru"], ["predicthq"], None, 60, 8000, SETTINGS), 0)
        for process in (api, worker):
            process.terminate.assert_called_once()
            process.wait.assert_called_once_with(timeout=5)
