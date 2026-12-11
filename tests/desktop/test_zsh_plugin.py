import importlib.util
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tests.utils import TempEnv


ROOT = Path(__file__).resolve().parents[2]
HOOK_PATH = ROOT / "plugins" / "zsh" / "hooks" / "zsh_rc.py"


def load_zsh_rc_hook():
    spec = importlib.util.spec_from_file_location("nyxuri_zsh_rc_test", HOOK_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load Zsh startup hook from {HOOK_PATH}")
    module = importlib.util.module_from_spec(spec)
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = write_bytecode
    return module


class TestZshStartupHook(unittest.TestCase):
    def setUp(self):
        self.hook = load_zsh_rc_hook()
        self.temp_env = TempEnv()
        self.env = self.temp_env.__enter__()
        zsh_config = self.env.env.config_dir / "zsh"
        zsh_config.mkdir(parents=True, exist_ok=True)
        (zsh_config / "config.zsh").write_text("# test config\n", encoding="utf-8")
        self.home_patch = patch("pathlib.Path.home", return_value=self.env.home)
        self.home_patch.start()

    def tearDown(self):
        self.home_patch.stop()
        self.temp_env.__exit__(None, None, None)

    def test_install_and_remove_preserve_existing_zshrc(self):
        zshrc = self.env.home / ".zshrc"
        original = "export EDITOR=nvim\n# user's config"
        zshrc.write_text(original, encoding="utf-8")

        self.assertEqual(self.hook.install(), 0)
        installed = zshrc.read_text(encoding="utf-8")
        self.assertIn(original, installed)
        self.assertIn("# >>> nyxuri-zsh-loader", installed)
        self.assertEqual(self.hook.install(), 0)
        self.assertEqual(self.hook.remove(), 0)
        self.assertEqual(zshrc.read_text(encoding="utf-8"), original)

    def test_remove_refuses_to_delete_a_modified_managed_block(self):
        zshrc = self.env.home / ".zshrc"
        self.assertEqual(self.hook.install(), 0)
        installed = zshrc.read_text(encoding="utf-8")
        modified = installed.replace(
            'source "$HOME/.config/zsh/config.zsh"',
            "source ~/custom.zsh",
        )
        zshrc.write_text(modified, encoding="utf-8")

        with patch("builtins.print"):
            self.assertEqual(self.hook.main("remove"), 1)

        self.assertEqual(zshrc.read_text(encoding="utf-8"), modified)

    def test_install_uses_deployed_dot_config_when_xdg_is_overridden(self):
        config_path = self.env.home / ".config" / "zsh" / "config.zsh"
        with patch.dict(
            "os.environ",
            {"XDG_CONFIG_HOME": str(self.env.home / "custom-config")},
        ):
            _, resolved_config = self.hook._paths()

        self.assertEqual(resolved_config, config_path)


class TestZshDoctor(unittest.TestCase):
    def test_enabled_zsh_checks_its_loader_without_requiring_fish(self):
        from nyxuri.system import doctor
        from nyxuri.state import store

        with TempEnv() as temp_env:
            store.set_plugin("zsh", state="enabled")
            (temp_env.home / ".zshrc").write_text(
                "# >>> nyxuri-zsh-loader\n", encoding="utf-8"
            )
            output = StringIO()
            with redirect_stdout(output):
                doctor._check_shell_integrations(temp_env.env)

        self.assertIn("Zsh", output.getvalue())
        self.assertNotIn("Fish", output.getvalue())


class TestZshTabCompletion(unittest.TestCase):
    def test_tab_keeps_completion_binding_and_lists_ambiguous_matches(self):
        source = (ROOT / "plugins" / "zsh" / "config.zsh").read_text(encoding="utf-8")

        self.assertIn("setopt AUTO_LIST", source)
        self.assertIn("unsetopt LIST_AMBIGUOUS", source)
        self.assertNotIn("_nyxuri_smart_tab", source)
        fzf_init = source.index("source <(fzf --zsh)")
        completion_binding = source.index("bindkey '^I' expand-or-complete")
        plugin_init = source.index('_nyxuri_load_plugin "fast-syntax-highlighting"')
        self.assertGreater(completion_binding, fzf_init)
        self.assertGreater(completion_binding, plugin_init)


@unittest.skipUnless(shutil.which("zsh"), "zsh interpreter is not installed")
class TestZshSyntax(unittest.TestCase):
    def test_config_and_completion_files_parse(self):
        files = [
            ROOT / "plugins" / "zsh" / "config.zsh",
            *sorted((ROOT / "plugins" / "zsh" / "functions").iterdir()),
        ]
        for path in files:
            if path.is_file():
                with self.subTest(path=path.name):
                    subprocess.run(["zsh", "-n", str(path)], check=True)


if __name__ == "__main__":
    unittest.main()
