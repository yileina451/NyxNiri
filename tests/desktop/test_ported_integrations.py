import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.utils import TempEnv

_REPO = Path(__file__).resolve().parents[2]
_FISH_CONFIG = _REPO / "plugins" / "fish" / "config.fish"
_PROXY_DISCOVER = _REPO / "plugins" / "fish" / "proxy-discover.py"
_FASTFETCH_RANDOM_LOGO = _REPO / "plugins" / "fastfetch" / "random_logo.sh"
_FASTFETCH_ROTATE = _REPO / "plugins" / "fastfetch" / "rotate.py"

sys.dont_write_bytecode = True
_PROXY_SPEC = importlib.util.spec_from_file_location("proxy_discover", _PROXY_DISCOVER)
proxy_discover = importlib.util.module_from_spec(_PROXY_SPEC)
_PROXY_SPEC.loader.exec_module(proxy_discover)


class TestProxyDiscovery(unittest.TestCase):
    def test_parser_keeps_loopback_listeners_and_valid_ports_only(self):
        output = """\
LISTEN 0 128 127.0.0.1:7890 0.0.0.0:*
LISTEN 0 128 [::1]:1080 [::]:*
LISTEN 0 128 0.0.0.0:9000 0.0.0.0:*
LISTEN 0 128 192.168.1.20:9999 0.0.0.0:*
LISTEN 0 128 127.0.0.1:65536 0.0.0.0:*
"""
        self.assertEqual(
            proxy_discover._parse_listeners(output),
            [("::1", 1080), ("127.0.0.1", 7890), ("127.0.0.1", 9000)],
        )

    def test_discovery_uses_ss_with_bounded_timeout_and_separate_protocols(self):
        result = subprocess.CompletedProcess(
            ["ss", "-H", "-ltn"],
            0,
            "LISTEN 0 128 127.0.0.1:46001 0.0.0.0:*\n"
            "LISTEN 0 128 127.0.0.1:46002 0.0.0.0:*\n",
            "",
        )
        probes = [
            (("127.0.0.1", 46001), True, False),
            (("127.0.0.1", 46002), False, True),
        ]
        with patch.object(proxy_discover.subprocess, "run", return_value=result) as run, \
             patch.object(proxy_discover, "_probe_listener", side_effect=probes):
            self.assertEqual(
                proxy_discover.discover(),
                ("http://127.0.0.1:46001", "socks5h://127.0.0.1:46002"),
            )

        self.assertEqual(run.call_args.args[0], ["ss", "-H", "-ltn"])
        self.assertEqual(
            run.call_args.kwargs,
            {"capture_output": True, "text": True, "timeout": 3, "check": False},
        )

    def test_discovery_does_not_invent_missing_proxy_protocol(self):
        result = subprocess.CompletedProcess(
            ["ss", "-H", "-ltn"],
            0,
            "LISTEN 0 128 127.0.0.1:46001 0.0.0.0:*\n",
            "",
        )
        for is_http, is_socks, expected in (
            (True, False, ("http://127.0.0.1:46001", None)),
            (False, True, (None, "socks5h://127.0.0.1:46001")),
        ):
            with self.subTest(http=is_http, socks=is_socks), \
                 patch.object(proxy_discover.subprocess, "run", return_value=result), \
                 patch.object(
                     proxy_discover,
                     "_probe_listener",
                     return_value=(("127.0.0.1", 46001), is_http, is_socks),
                 ):
                self.assertEqual(proxy_discover.discover(), expected)

    def test_ambiguous_proxy_listeners_require_manual_choice(self):
        result = subprocess.CompletedProcess(
            ["ss", "-H", "-ltn"],
            0,
            "LISTEN 0 128 127.0.0.1:46001 0.0.0.0:*\n"
            "LISTEN 0 128 127.0.0.1:46002 0.0.0.0:*\n",
            "",
        )
        with patch.object(proxy_discover.subprocess, "run", return_value=result), \
             patch.object(
                 proxy_discover,
                 "_probe_listener",
                 side_effect=[
                     (("127.0.0.1", 46001), True, False),
                     (("127.0.0.1", 46002), True, False),
                 ],
             ):
            with self.assertRaisesRegex(RuntimeError, "多个代理端口"):
                proxy_discover.discover()

    def test_http_probe_sends_connect_and_accepts_auth_challenge(self):
        connection = unittest.mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.return_value = b"HTTP/1.1 407 Proxy Authentication Required\r\n"

        with patch.object(proxy_discover.socket, "create_connection", return_value=connection) as connect:
            self.assertTrue(proxy_discover._probe_http_connect("127.0.0.1", 7890))

        connect.assert_called_once_with(("127.0.0.1", 7890), timeout=proxy_discover._SOCKET_TIMEOUT)
        self.assertTrue(connection.sendall.call_args.args[0].startswith(b"CONNECT example.com:443"))

    def test_socks_probe_rejects_no_acceptable_method(self):
        connection = unittest.mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.return_value = b"\x05\xff"

        with patch.object(proxy_discover.socket, "create_connection", return_value=connection):
            self.assertFalse(proxy_discover._probe_socks5("127.0.0.1", 7891))


@unittest.skipUnless(shutil.which("fish"), "fish is required")
class TestFishProxyCommands(unittest.TestCase):
    def setUp(self):
        self.ctx = TempEnv()
        self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__)
        self.bin_dir = self.ctx.home / "bin"
        self.bin_dir.mkdir()
        self.calls = self.ctx.home / "dbus-calls"
        self.python_calls = self.ctx.home / "python-calls"
        self.fish_config_dir = self.ctx.home / ".config" / "fish"
        self.fish_config_dir.mkdir(parents=True)

    def _write_command(self, name, body):
        command = self.bin_dir / name
        command.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        command.chmod(0o755)
        return command

    def _run(self, expression):
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:/usr/bin:/bin"
        return subprocess.run(
            [
                shutil.which("fish"),
                "--no-config",
                "-c",
                f'set -g __fish_config_dir "{self.fish_config_dir}"; '
                f'source "{_FISH_CONFIG}"; {expression}',
            ],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )

    def test_manual_proxy_syncs_http_and_socks_environment(self):
        self._write_command("dbus-update-activation-environment", 'printf "%s\\n" "$@" >"$CALLS"')
        env = os.environ.copy()
        env["CALLS"] = str(self.calls)
        with patch.dict(os.environ, env, clear=True):
            result = self._run("proxy_on 10808")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.calls.read_text(encoding="utf-8").splitlines(),
            [
                "--systemd",
                "http_proxy=http://127.0.0.1:10808",
                "https_proxy=http://127.0.0.1:10808",
                "all_proxy=socks5h://127.0.0.1:10808",
                "HTTP_PROXY=http://127.0.0.1:10808",
                "HTTPS_PROXY=http://127.0.0.1:10808",
                "ALL_PROXY=socks5h://127.0.0.1:10808",
            ],
        )

    def test_proxy_off_clears_desktop_environment(self):
        self._write_command("dbus-update-activation-environment", 'printf "%s\\n" "$@" >"$CALLS"')
        env = os.environ.copy()
        env["CALLS"] = str(self.calls)
        with patch.dict(os.environ, env, clear=True):
            result = self._run("proxy_off")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.calls.read_text(encoding="utf-8").splitlines(),
            [
                "--systemd",
                "http_proxy=",
                "https_proxy=",
                "all_proxy=",
                "HTTP_PROXY=",
                "HTTPS_PROXY=",
                "ALL_PROXY=",
            ],
        )

    def test_proxy_on_uses_separately_discovered_endpoints(self):
        self._write_command(
            "python3",
            'printf "%s\\n" "$@" >"$PYTHON_CALLS"; '
            'printf "%s\\n" "http=http://127.0.0.1:46001" "socks=socks5h://127.0.0.1:46002"',
        )
        self._write_command("dbus-update-activation-environment", 'printf "%s\\n" "$@" >"$CALLS"')
        env = os.environ.copy()
        env["CALLS"] = str(self.calls)
        env["PYTHON_CALLS"] = str(self.python_calls)
        with patch.dict(os.environ, env, clear=True):
            result = self._run("proxy_on")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.calls.read_text(encoding="utf-8").splitlines()[1:],
            [
                "http_proxy=http://127.0.0.1:46001",
                "https_proxy=http://127.0.0.1:46001",
                "all_proxy=socks5h://127.0.0.1:46002",
                "HTTP_PROXY=http://127.0.0.1:46001",
                "HTTPS_PROXY=http://127.0.0.1:46001",
                "ALL_PROXY=socks5h://127.0.0.1:46002",
            ],
        )
        self.assertEqual(
            self.python_calls.read_text(encoding="utf-8").strip(),
            str(self.fish_config_dir / "proxy-discover.py"),
        )

    def test_proxy_on_keeps_the_scheme_when_only_one_protocol_is_found(self):
        self._write_command("dbus-update-activation-environment", 'printf "%s\\n" "$@" >"$CALLS"')
        env = os.environ.copy()
        env["CALLS"] = str(self.calls)

        for output, endpoint in (
            ('http=http://127.0.0.1:46001', "http://127.0.0.1:46001"),
            ('socks=socks5h://127.0.0.1:46002', "socks5h://127.0.0.1:46002"),
        ):
            with self.subTest(endpoint=endpoint):
                self._write_command("python3", f'printf "%s\\n" "{output}"')
                with patch.dict(os.environ, env, clear=True):
                    result = self._run("proxy_on")

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    self.calls.read_text(encoding="utf-8").splitlines()[1:],
                    [
                        f"http_proxy={endpoint}",
                        f"https_proxy={endpoint}",
                        f"all_proxy={endpoint}",
                        f"HTTP_PROXY={endpoint}",
                        f"HTTPS_PROXY={endpoint}",
                        f"ALL_PROXY={endpoint}",
                    ],
                )


class TestFastfetchRotation(unittest.TestCase):
    def setUp(self):
        self.ctx = TempEnv()
        self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__)
        self.config_dir = self.ctx.home / ".config" / "fastfetch"

    def _run(self, mode):
        return subprocess.run(
            [sys.executable, str(_FASTFETCH_ROTATE), mode],
            capture_output=True,
            text=True,
            timeout=10,
            env=os.environ.copy(),
        )

    def test_fastfetch_config_uses_xdg_paths_for_logo_and_quote_rotation(self):
        config_path = _REPO / "plugins" / "fastfetch" / "config.jsonc"
        config = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertIn("XDG_CONFIG_HOME", config["logo"]["source"])
        self.assertTrue(
            any(
                module.get("type") == "command"
                and "XDG_CONFIG_HOME" in module.get("text", "")
                and 'rotate.py" quote' in module.get("text", "")
                for module in config["modules"]
            )
        )

    @unittest.skipUnless(shutil.which("fastfetch"), "fastfetch is required")
    def test_fastfetch_config_runs_logo_and_quote_rotation_from_custom_xdg_home(self):
        xdg_config = self.ctx.home / "custom-config"
        fastfetch_dir = xdg_config / "fastfetch"
        shutil.copytree(
            _REPO / "plugins" / "fastfetch",
            fastfetch_dir,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        env = os.environ.copy()
        env["XDG_CONFIG_HOME"] = str(xdg_config)
        env["TERM"] = "xterm-256color"

        result = subprocess.run(
            [
                "fastfetch",
                "--config",
                str(fastfetch_dir / "config.jsonc"),
                "--show-errors",
            ],
            capture_output=True,
            timeout=30,
            env=env,
        )
        stdout = result.stdout.decode("utf-8", errors="replace")
        stderr = result.stderr.decode("utf-8", errors="replace")

        self.assertEqual(result.returncode, 0, stderr)
        self.assertNotIn("Failed to resolve logo source", stderr)
        self.assertNotIn("command not found", stdout)
        self.assertTrue((fastfetch_dir / ".logo_sequence").is_file())

    def _install_fake_fastfetch(self):
        fake_bin = self.ctx.home / "bin"
        fake_bin.mkdir()
        args_path = self.ctx.home / "fastfetch-args.json"
        fake_fastfetch = fake_bin / "fastfetch"
        fake_fastfetch.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "Path(os.environ['FASTFETCH_ARGS']).write_text(json.dumps(sys.argv[1:]))\n",
            encoding="utf-8",
        )
        fake_fastfetch.chmod(0o755)

        return fake_bin, args_path

    def _run_start(self, term, kitty_window_id=None):
        fake_bin, args_path = self._install_fake_fastfetch()
        env = os.environ.copy()
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["TERM"] = term
        if kitty_window_id is None:
            env.pop("KITTY_WINDOW_ID", None)
        else:
            env["KITTY_WINDOW_ID"] = kitty_window_id
        env["FASTFETCH_ARGS"] = str(args_path)
        result = subprocess.run(
            [sys.executable, str(_FASTFETCH_ROTATE), "start"],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
        return result, args_path

    def test_start_uses_chafa_for_alacritty_and_selects_one_logo(self):
        logos = self.config_dir / "logos"
        logos.mkdir(parents=True)
        for name in ("one.png", "two.png"):
            (logos / name).write_bytes(b"")

        result, args_path = self._run_start("alacritty")
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = json.loads(args_path.read_text(encoding="utf-8"))
        self.assertEqual(arguments[:2], ["--logo-type", "chafa"])
        self.assertEqual(arguments[2], "--logo")
        self.assertTrue(Path(arguments[3]).is_file())
        self.assertEqual(arguments[4:], ["--logo-height", "18"])
        state = json.loads(
            (self.ctx.home / ".cache" / "nyxuri" / "fastfetch" / "logo.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(len(state["remaining"]), 1)

    def test_start_uses_kitty_protocol_when_kitty_is_detected(self):
        logos = self.config_dir / "logos"
        logos.mkdir(parents=True)
        (logos / "one.png").write_bytes(b"")
        result, args_path = self._run_start("xterm-kitty")
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = json.loads(args_path.read_text(encoding="utf-8"))
        self.assertEqual(arguments[:2], ["--logo-type", "kitty"])
        self.assertEqual(arguments[2], "--logo")

    def test_start_keeps_fastfetch_logo_disabled_on_linux_console(self):
        result, args_path = self._run_start("linux")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(args_path.read_text(encoding="utf-8")),
            ["--logo", "none"],
        )

    def test_start_uses_default_fastfetch_logo_when_no_images_are_installed(self):
        result, args_path = self._run_start("alacritty")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(args_path.read_text(encoding="utf-8")), [])

    def test_logos_rotate_without_repeats_and_keep_state_in_cache(self):
        logos = self.config_dir / "logos"
        logos.mkdir(parents=True)
        for name in ("one.png", "two.webp", "three.jpeg"):
            (logos / name).write_bytes(b"")

        first_cycle = [self._run("logo").stdout.strip() for _ in range(3)]
        second_cycle = [self._run("logo").stdout.strip() for _ in range(3)]

        self.assertEqual(len(set(first_cycle)), 3)
        self.assertEqual(len(set(second_cycle)), 3)
        self.assertNotEqual(first_cycle[0], second_cycle[0])
        self.assertTrue(all(Path(path).is_file() for path in first_cycle + second_cycle))
        self.assertTrue((self.ctx.home / ".cache" / "nyxuri" / "fastfetch" / "logo.json").is_file())
        self.assertFalse((logos / ".logo_sequence").exists())

    @unittest.skipUnless(shutil.which("bash"), "bash is required")
    def test_random_logo_script_rotates_images_and_tracks_cycle_start(self):
        logos = self.config_dir / "logos"
        logos.mkdir(parents=True)
        for name in ("one.png", "two.jpg", "three.webp"):
            (logos / name).write_bytes(b"")

        def select_logo():
            result = subprocess.run(
                ["bash", str(_FASTFETCH_RANDOM_LOGO)],
                capture_output=True,
                text=True,
                timeout=10,
                env=os.environ.copy(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        first_cycle = [select_logo() for _ in range(3)]
        first_file = self.config_dir / ".logo_first"
        self.assertEqual(len(set(first_cycle)), 3)
        self.assertEqual(
            first_file.read_text(encoding="utf-8").strip(),
            Path(first_cycle[0]).name,
        )

        second_cycle = [select_logo() for _ in range(3)]
        self.assertEqual(len(set(second_cycle)), 3)
        self.assertNotEqual(first_cycle[0], second_cycle[0])

    @unittest.skipUnless(shutil.which("bash"), "bash is required")
    def test_random_logo_script_reuses_absolute_state_from_another_home(self):
        logos = self.config_dir / "logos"
        logos.mkdir(parents=True)
        for name in ("one.png", "two.webp"):
            (logos / name).write_bytes(b"")
        (self.config_dir / ".logo_sequence").write_text(
            "/old-computer/.config/fastfetch/logos/one.png\n"
            "/old-computer/.config/fastfetch/logos/two.webp\n",
            encoding="utf-8",
        )
        (self.config_dir / ".logo_first").write_text(
            "/old-computer/.config/fastfetch/logos/two.webp\n",
            encoding="utf-8",
        )

        result = subprocess.run(
            ["bash", str(_FASTFETCH_RANDOM_LOGO)],
            capture_output=True,
            text=True,
            timeout=10,
            env=os.environ.copy(),
        )

        selected = Path(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(selected.is_file())
        self.assertEqual(selected.parent, logos)
        self.assertEqual(
            (self.config_dir / ".logo_sequence").read_text(encoding="utf-8").strip(),
            "two.webp",
        )

    @unittest.skipUnless(shutil.which("bash"), "bash is required")
    def test_random_logo_script_uses_custom_xdg_config_home(self):
        xdg_config = self.ctx.home / "custom config"
        fastfetch_dir = xdg_config / "fastfetch"
        logos = fastfetch_dir / "logos"
        logos.mkdir(parents=True)
        (logos / "one.png").write_bytes(b"")

        env = os.environ.copy()
        env["XDG_CONFIG_HOME"] = str(xdg_config)
        result = subprocess.run(
            ["bash", str(_FASTFETCH_RANDOM_LOGO)],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(logos / "one.png"))
        self.assertTrue((fastfetch_dir / ".logo_first").is_file())
        self.assertFalse((self.config_dir / ".logo_first").exists())

    @unittest.skipUnless(shutil.which("bash"), "bash is required")
    def test_random_logo_script_returns_failure_when_no_images_exist(self):
        result = subprocess.run(
            ["bash", str(_FASTFETCH_RANDOM_LOGO)],
            capture_output=True,
            text=True,
            timeout=10,
            env=os.environ.copy(),
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_quotes_skip_blank_lines_and_use_a_full_cycle(self):
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "quotes.txt").write_text("one\n\n two \nthree\n", encoding="utf-8")

        first_cycle = [self._run("quote").stdout.strip() for _ in range(3)]
        second_cycle = [self._run("quote").stdout.strip() for _ in range(3)]

        self.assertEqual(set(first_cycle), {"one", "two", "three"})
        self.assertEqual(set(second_cycle), {"one", "two", "three"})
        self.assertNotEqual(first_cycle[0], second_cycle[0])

    def test_missing_logos_fall_back_to_fastfetch_default(self):
        result = self._run("logo")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_missing_quotes_use_default_line(self):
        result = self._run("quote")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Stay libre")
