#!/usr/bin/env python3
"""Manage Nyxuri's source block in the user's Zsh startup file."""

import os
import re
import stat
import tempfile
from pathlib import Path

_START_PREFIX = "# >>> nyxuri-zsh-loader"
_END_MARKER = "# <<< nyxuri-zsh-loader <<<"
_START_RE = re.compile(
    r"^# >>> nyxuri-zsh-loader created=(0|1) separator=(0|1) >>>$"
)
_SOURCE_BLOCK = (
    'if [[ -r "${XDG_CONFIG_HOME:-$HOME/.config}/zsh/config.zsh" ]]; then\n'
    '    source "${XDG_CONFIG_HOME:-$HOME/.config}/zsh/config.zsh"\n'
    "fi\n"
    f"{_END_MARKER}\n"
)


class HookError(Exception):
    pass


def _paths() -> tuple[Path, Path]:
    home = Path.home()
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    return home / ".zshrc", config_home / "zsh" / "config.zsh"


def _read(path: Path) -> tuple[str, bytes | None]:
    if path.is_symlink():
        raise HookError(f"refusing to replace symlink: {path}")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return "", None
    except OSError as error:
        raise HookError(f"cannot read {path}: {error}") from error
    if not path.is_file():
        raise HookError(f"not a regular file: {path}")
    try:
        return raw.decode("utf-8"), raw
    except UnicodeDecodeError as error:
        raise HookError(f"not UTF-8; refusing to edit {path}") from error


def _block(created: bool, separator: bool) -> str:
    marker = (
        f"{_START_PREFIX} created={int(created)} "
        f"separator={int(separator)} >>>\n"
    )
    return marker + _SOURCE_BLOCK


def _write_atomic(path: Path, content: str, expected: bytes | None) -> None:
    if expected is None:
        if path.exists() or path.is_symlink():
            raise HookError(f"{path} changed while the Zsh hook was running")
        mode = 0o644
    else:
        try:
            if path.read_bytes() != expected:
                raise HookError(f"{path} changed while the Zsh hook was running")
            mode = stat.S_IMODE(path.stat().st_mode)
        except OSError as error:
            raise HookError(f"cannot inspect {path}: {error}") from error

    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.nyxuri-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def install() -> int:
    rc_path, config_path = _paths()
    if not config_path.is_file():
        raise HookError(f"Zsh config is missing: {config_path}")
    text, original = _read(rc_path)
    if _START_PREFIX in text or _END_MARKER in text:
        if text.count(_START_PREFIX) == 1 and text.count(_END_MARKER) == 1:
            start_line = next(
                line for line in text.splitlines()
                if line.startswith(_START_PREFIX)
            )
            match = _START_RE.fullmatch(start_line)
            if match:
                expected_block = _block(match.group(1) == "1", match.group(2) == "1")
                if expected_block in text:
                    print("[•] Nyxuri Zsh 启动入口已存在")
                    return 0
        raise HookError("发现不完整或已修改的 Nyxuri Zsh 标记；未改动 ~/.zshrc")

    created = original is None
    separator = bool(text and not text.endswith("\n"))
    addition = ("\n" if separator else "") + _block(created, separator)
    _write_atomic(rc_path, text + addition, original)
    print("[✓] 已添加 Nyxuri Zsh 启动入口")
    return 0


def remove() -> int:
    rc_path, original = _paths()[0], None
    text, original = _read(rc_path)
    if original is None:
        print("[•] ~/.zshrc 不存在，无需清理")
        return 0

    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith(_START_PREFIX)]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == _END_MARKER]
    if not starts and not ends:
        print("[•] 未发现 Nyxuri Zsh 启动入口")
        return 0
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0]:
        raise HookError("Nyxuri Zsh 标记不完整；未改动 ~/.zshrc")

    match = _START_RE.fullmatch(lines[starts[0]].rstrip("\r\n"))
    if match is None:
        raise HookError("Nyxuri Zsh 标记已修改；未改动 ~/.zshrc")
    created = match.group(1) == "1"
    separator = match.group(2) == "1"
    actual_block = "".join(lines[starts[0]:ends[0] + 1])
    if actual_block != _block(created, separator):
        raise HookError("Nyxuri Zsh source 块已修改；未改动 ~/.zshrc")

    prefix = "".join(lines[:starts[0]])
    suffix = "".join(lines[ends[0] + 1:])
    if separator:
        if not prefix.endswith("\n"):
            raise HookError("Nyxuri Zsh separator is inconsistent; refusing cleanup")
        prefix = prefix[:-1]
    updated = prefix + suffix

    if created and not updated:
        try:
            if rc_path.read_bytes() != original:
                raise HookError(f"{rc_path} changed while the Zsh hook was running")
            rc_path.unlink()
        except OSError as error:
            raise HookError(f"cannot remove {rc_path}: {error}") from error
    else:
        _write_atomic(rc_path, updated, original)
    print("[✓] 已移除 Nyxuri Zsh 启动入口")
    return 0


def main(action: str) -> int:
    try:
        return install() if action == "install" else remove()
    except (HookError, OSError) as error:
        print(f"[!] Zsh 配置钩子失败：{error}")
        return 1
