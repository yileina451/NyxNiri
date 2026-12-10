import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from nyxuri.deploy import workflows
from nyxuri.system.env import CORE_DEPS
from tests.utils import TempEnv


class TestShellSelection(unittest.TestCase):
    def test_first_install_selects_login_shell_as_radio_choice(self):
        with TempEnv(), patch.dict(os.environ, {"SHELL": "/usr/bin/zsh"}), patch(
            "nyxuri.deploy.workflows.is_dep_installed", return_value=True
        ):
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
        with patch.dict(os.environ, {"SHELL": "/usr/bin/zsh"}):
            selected = workflows._select_default_shell(["kitty", "fish", "zsh"])

        self.assertEqual(selected, ["kitty", "zsh"])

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
            workflows._phase_preflight_check("config", ["zsh"], False, False)

        self.assertIn("~/.zshrc", output.getvalue())


if __name__ == "__main__":
    unittest.main()
