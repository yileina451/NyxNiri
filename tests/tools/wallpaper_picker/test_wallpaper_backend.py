import importlib.util
import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tests.utils import TempEnv


_BACKEND = (
    Path(__file__).resolve().parents[3]
    / "plugins"
    / "noctalia"
    / "tools"
    / "wallpaper_picker"
    / "backend.py"
)


def _load_backend():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("wallpaper_backend_under_test", _BACKEND)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestStaticWallpaperCommand(unittest.TestCase):
    def setUp(self):
        self._env = TempEnv()
        self._env.__enter__()
        self.addCleanup(self._env.__exit__)
        self.backend = _load_backend()

    def test_command_failure_is_not_reported_as_success(self):
        path = "/tmp/wallpaper.png"
        results = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 1, "", "Noctalia is unavailable"),
        ]
        with patch.object(self.backend, "_write_mpvpaper_assignments"), \
             patch.object(self.backend, "_clear_mpvpaper"), \
             patch.object(self.backend.subprocess, "run", side_effect=results) as run, \
             patch.object(self.backend.subprocess, "Popen") as popen:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                result = self.backend.apply_static_wallpaper(path)

        self.assertFalse(result)
        self.assertIn("Noctalia is unavailable", stderr.getvalue())
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual(
            run.call_args_list[1].args[0],
            ["noctalia", "msg", "wallpaper-set", path],
        )
        self.assertEqual(run.call_args_list[1].kwargs["timeout"], 10)
        popen.assert_not_called()

    def test_success_waits_for_noctalia_wallpaper_set(self):
        path = "/tmp/wallpaper.png"
        results = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "", ""),
        ]
        with patch.object(self.backend, "_write_mpvpaper_assignments"), \
             patch.object(self.backend, "_clear_mpvpaper"), \
             patch.object(self.backend.subprocess, "run", side_effect=results) as run, \
             patch.object(self.backend.subprocess, "Popen") as popen:
            result = self.backend.apply_static_wallpaper(path)

        self.assertTrue(result)
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual(
            run.call_args_list[1].args[0],
            ["noctalia", "msg", "wallpaper-set", path],
        )
        self.assertEqual(run.call_args_list[1].kwargs["timeout"], 10)
        popen.assert_not_called()

    def test_command_timeout_is_reported_as_failure(self):
        path = "/tmp/wallpaper.png"
        results = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.TimeoutExpired(
                ["noctalia", "msg", "wallpaper-set", path], 10
            ),
        ]
        with patch.object(self.backend, "_write_mpvpaper_assignments"), \
             patch.object(self.backend, "_clear_mpvpaper"), \
             patch.object(self.backend.subprocess, "run", side_effect=results) as run, \
             patch.object(self.backend.subprocess, "Popen") as popen:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                result = self.backend.apply_static_wallpaper(path)

        self.assertFalse(result)
        self.assertIn("timed out", stderr.getvalue())
        self.assertEqual(run.call_args_list[1].kwargs["timeout"], 10)
        popen.assert_not_called()
