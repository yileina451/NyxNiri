"""Read and switch the current user's default login shell."""

import os
import pwd
import shutil
import subprocess
import sys

from nyxuri.system.ask import run_command
from nyxuri.system.i18n import msg

SUPPORTED_LOGIN_SHELLS = ("fish", "zsh")


def current_login_shell() -> str:
    """Return the shell recorded for the current uid, or an empty string if unknown."""
    try:
        return pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        return ""


def switch_login_shell(name: str) -> bool:
    """Switch the account shell through chsh, preserving the active prompt/TTY."""
    if name not in SUPPORTED_LOGIN_SHELLS:
        raise ValueError(f"unsupported login shell: {name}")

    shell_path = shutil.which(name)
    if shell_path is None:
        print(msg("login_shell_program_missing", name), file=sys.stderr)
        return False

    current = current_login_shell()
    if current and os.path.realpath(current) == os.path.realpath(shell_path):
        print(msg("login_shell_already_set", name))
        return True

    chsh = shutil.which("chsh")
    if chsh is None:
        print(msg("login_shell_chsh_missing"), file=sys.stderr)
        return False

    print(msg("login_shell_switching", name))
    try:
        result = run_command([chsh, "-s", shell_path], timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(msg("login_shell_switch_failed", name, error), file=sys.stderr)
        return False

    if result.returncode != 0:
        print(msg("login_shell_switch_failed", name, result.returncode), file=sys.stderr)
        return False

    print(msg("login_shell_switched", name))
    return True
