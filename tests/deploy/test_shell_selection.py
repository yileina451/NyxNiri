import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nyxuri.deploy import workflows
from nyxuri.system.env import CORE_DEPS
from tests.utils import TempEnv


class TestShellSelection(unittest.TestCase):
    def test_first_install_selects_login_shell_as_radio_choice(self):
        with TempEnv(), patch.object(
            workflows, "current_login_shell", return_value="/usr/bin/zsh"
        ), patch("nyxuri.deploy.workflows.is_dep_installed", return_value=True):
            entries = workflows.build_master_component_entries(is_update=False, mode="config")

        shell_entries = [entry for entry in entries if entry.key in ("config_fish", "config_zsh")]
        self.assertEqual({entry.key for entry in shell_entries}, {"config_fish", "config_zsh"})
        self.assertEqual({entry.radio_group for entry in shell_entries}, {"shell"})
        self.assertEqual(
            {entry.key for entry in shell_entries if entry.checked},
            {"config_zsh"},
        )

    def test_updates_allow_both_existing_shell_plugins(self):
        with TempEnv(), patch(
            "nyxuri.deploy.workflows.discover_config_items",
            return_value=["fish", "zsh"],
        ), patch("nyxuri.deploy.workflows.is_dep_installed", return_value=True):
            entries = workflows.build_master_component_entries(is_update=True, mode="config")

        shell_entries = [entry for entry in entries if entry.key in ("config_fish", "config_zsh")]
        self.assertEqual({entry.key for entry in shell_entries if entry.checked}, {"config_fish", "config_zsh"})
        self.assertTrue(all(entry.radio_group is None for entry in shell_entries))

    def test_noninteractive_install_keeps_only_the_preferred_shell(self):
        with patch.object(workflows, "current_login_shell", return_value="/usr/bin/zsh"):
            selected = workflows._select_default_shell(["kitty", "fish", "zsh"])

        self.assertEqual(selected, ["kitty", "zsh"])

    def test_login_shell_switch_uses_chsh_with_the_tty_aware_runner(self):
        from nyxuri.system import login_shell

        with TempEnv(), \
             patch.object(login_shell, "current_login_shell", return_value="/usr/bin/fish"), \
             patch.object(login_shell.shutil, "which", side_effect={
                 "zsh": "/usr/bin/zsh",
                 "chsh": "/usr/bin/chsh",
             }.get), \
             patch.object(
                 login_shell, "run_command",
                 return_value=subprocess.CompletedProcess([], 0),
             ) as run_command:
            self.assertTrue(login_shell.switch_login_shell("zsh"))

        run_command.assert_called_once_with(
            ["/usr/bin/chsh", "-s", "/usr/bin/zsh"], timeout=120
        )

    def test_login_shell_switch_skips_chsh_when_already_current(self):
        from nyxuri.system import login_shell

        with TempEnv(), \
             patch.object(login_shell, "current_login_shell", return_value="/usr/bin/zsh"), \
             patch.object(login_shell.shutil, "which", return_value="/usr/bin/zsh"), \
             patch.object(login_shell, "run_command") as run_command:
            self.assertTrue(login_shell.switch_login_shell("zsh"))

        run_command.assert_not_called()

    def test_login_shell_switch_reports_chsh_failure(self):
        from nyxuri.system import login_shell

        output = StringIO()
        with TempEnv(), \
             patch.object(login_shell, "current_login_shell", return_value="/usr/bin/fish"), \
             patch.object(login_shell.shutil, "which", side_effect={
                 "zsh": "/usr/bin/zsh",
                 "chsh": "/usr/bin/chsh",
             }.get), \
             patch.object(
                 login_shell, "run_command",
                 return_value=subprocess.CompletedProcess([], 1),
             ), \
             redirect_stderr(output):
            self.assertFalse(login_shell.switch_login_shell("zsh"))

        self.assertIn("zsh", output.getvalue())
        self.assertIn("1", output.getvalue())

    def test_explicit_shell_choice_changes_login_shell_after_successful_deploy(self):
        for shell in ("fish", "zsh"):
            with self.subTest(shell=shell), TempEnv():
                events = []
                with patch.object(workflows.catalog, "plugin_ids", return_value=[shell]), \
                     patch.object(
                         workflows.engine,
                         "plugin_on",
                         side_effect=lambda plugin_id, **_: (
                             events.append(f"deployed:{plugin_id}") or
                             [SimpleNamespace(ok=True)]
                         ),
                     ), \
                     patch.object(workflows, "format_steps", return_value=[]), \
                     patch.object(workflows, "_sync_gateway_scripts"), \
                     patch.object(workflows, "_finish_successful_deploy"), \
                     patch.object(
                         workflows, "switch_login_shell", create=True,
                         side_effect=lambda selected: events.append(f"shell:{selected}"),
                     ) as switch_shell:
                    result = workflows.install_configs_workflow(
                        "config",
                        selection={
                            "configs": [shell],
                            "wallpapers": False,
                            "backup": False,
                        },
                        skip_packages=True,
                    )

                self.assertTrue(result)
                self.assertEqual(events, [f"deployed:{shell}", f"shell:{shell}"])
                switch_shell.assert_called_once_with(shell)

    def test_failed_shell_config_does_not_change_login_shell(self):
        with TempEnv(), \
             patch.object(workflows.catalog, "plugin_ids", return_value=["zsh"]), \
             patch.object(
                 workflows.engine,
                 "plugin_on",
                 return_value=[SimpleNamespace(ok=False)],
             ), \
             patch.object(workflows, "format_steps", return_value=[]), \
             patch.object(workflows, "_sync_gateway_scripts"), \
             patch.object(workflows, "render_completion_screen"), \
             patch.object(workflows, "switch_login_shell", create=True) as switch_shell:
            result = workflows.install_configs_workflow(
                "config",
                selection={
                    "configs": ["zsh"],
                    "wallpapers": False,
                    "backup": False,
                },
                skip_packages=True,
            )

        self.assertFalse(result)
        switch_shell.assert_not_called()

    def test_noninteractive_default_does_not_change_login_shell(self):
        with TempEnv(), \
             patch.object(workflows.sys, "stdin", SimpleNamespace(isatty=lambda: False)), \
             patch.object(workflows, "discover_config_items", return_value=["fish", "zsh"]), \
             patch.object(workflows, "current_login_shell", return_value="/usr/bin/fish"), \
             patch.object(workflows, "wallpapers_pack_present", return_value=True), \
             patch.object(workflows.catalog, "plugin_ids", return_value=["fish"]), \
             patch.object(
                 workflows.engine,
                 "plugin_on",
                 return_value=[SimpleNamespace(ok=True)],
             ), \
             patch.object(workflows, "format_steps", return_value=[]), \
             patch.object(workflows, "_configs_need_root", return_value=False), \
             patch.object(workflows, "_sync_gateway_scripts"), \
             patch.object(workflows, "_finish_successful_deploy"), \
             patch.object(workflows, "switch_login_shell") as switch_shell:
            result = workflows.install_configs_workflow("config")

        self.assertTrue(result)
        switch_shell.assert_not_called()

    def test_shell_packages_are_owned_by_their_plugins(self):
        with TempEnv():
            manifests = dict(workflows.discover_manifest_apps())

        self.assertNotIn("fish", CORE_DEPS)
        self.assertEqual(manifests["fish"].packages_repo, ["fish"])
        self.assertEqual(manifests["zsh"].packages_repo[0], "zsh")
        self.assertEqual(manifests["zsh"].post_install, "setup-zsh")
        self.assertEqual(manifests["zsh"].post_remove, "remove-zsh")
        hook_dir = Path(__file__).resolve().parents[2] / "plugins" / "zsh" / "hooks"
        self.assertTrue(os.access(hook_dir / "setup-zsh", os.X_OK))
        self.assertTrue(os.access(hook_dir / "remove-zsh", os.X_OK))

    def test_preflight_explains_the_managed_zshrc_edit(self):
        output = StringIO()
        with patch("nyxuri.deploy.workflows._configs_need_root", return_value=False), \
             redirect_stdout(output):
            workflows._phase_preflight_check(
                "config", ["zsh"], False, False, change_login_shell=True
            )

        self.assertIn("~/.zshrc", output.getvalue())
        self.assertIn("登录 Shell", output.getvalue())


if __name__ == "__main__":
    unittest.main()
