#!/usr/bin/env python3
"""Choose Fastfetch logos and quotes without repeats within each cycle."""

import fcntl
import json
import os
import random
import sys
import tempfile
from pathlib import Path

_LOGO_SUFFIXES = {".gif", ".jpeg", ".jpg", ".png", ".webp"}


def _config_dir() -> Path:
    home = Path.home()
    return Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "fastfetch"


def _cache_dir() -> Path:
    home = Path.home()
    return Path(os.environ.get("XDG_CACHE_HOME", home / ".cache")) / "nyxuri" / "fastfetch"


def _items(mode: str) -> list[str]:
    config_dir = _config_dir()
    if mode == "logo":
        logos = config_dir / "logos"
        if not logos.is_dir():
            return []
        return sorted(
            str(path)
            for path in logos.iterdir()
            if path.is_file() and path.suffix.lower() in _LOGO_SUFFIXES
        )

    quotes_path = config_dir / "quotes.txt"
    if not quotes_path.is_file():
        return []
    return [line.strip() for line in quotes_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _read_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return state if isinstance(state, dict) else {}


def _write_state(path: Path, state: dict) -> None:
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary_name, path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _next_item(mode: str, items: list[str]) -> str | None:
    if not items:
        return None

    cache_dir = _cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    state_path = cache_dir / f"{mode}.json"
    lock_path = cache_dir / f"{mode}.lock"

    with lock_path.open("a", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        state = _read_state(state_path)
        previous_first = state.get("previous_first")
        if previous_first not in items:
            previous_first = None

        if state.get("items") == items and isinstance(state.get("remaining"), list):
            remaining = list(dict.fromkeys(
                item for item in state["remaining"] if isinstance(item, str) and item in items
            ))
        else:
            remaining = []

        if not remaining:
            remaining = list(items)
            random.shuffle(remaining)
            if len(remaining) > 1 and remaining[0] == previous_first:
                remaining[0], remaining[1] = remaining[1], remaining[0]
            cycle_first = remaining[0]
        else:
            cycle_first = state.get("cycle_first")

        selected = remaining.pop(0)
        if not remaining:
            previous_first = cycle_first if cycle_first in items else selected

        _write_state(
            state_path,
            {
                "items": items,
                "remaining": remaining,
                "cycle_first": cycle_first,
                "previous_first": previous_first,
            },
        )
        return selected


def _start_fastfetch() -> int:
    if os.environ.get("TERM") == "linux":
        arguments = ["fastfetch", "--logo", "none"]
    else:
        try:
            selected = _next_item("logo", _items("logo"))
        except OSError as error:
            print(f"[!] Fastfetch rotation failed: {error}", file=sys.stderr)
            return 1

        if selected is None:
            arguments = ["fastfetch"]
        else:
            logo_type = (
                "kitty"
                if os.environ.get("TERM") == "xterm-kitty"
                or os.environ.get("KITTY_WINDOW_ID")
                else "chafa"
            )
            arguments = [
                "fastfetch",
                "--logo-type",
                logo_type,
                "--logo",
                selected,
                "--logo-height",
                "18",
            ]

    try:
        os.execvp(arguments[0], arguments)
    except OSError as error:
        print(f"[!] Fastfetch launch failed: {error}", file=sys.stderr)
        return 127

    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments == ["start"]:
        return _start_fastfetch()
    if len(arguments) != 1 or arguments[0] not in {"logo", "quote"}:
        print("usage: rotate.py {logo|quote|start}", file=sys.stderr)
        return 2

    mode = arguments[0]
    try:
        items = _items(mode)
        if mode == "quote" and not items:
            print("Stay libre")
            return 0
        selected = _next_item(mode, items)
    except OSError as error:
        print(f"[!] Fastfetch rotation failed: {error}", file=sys.stderr)
        return 1

    if selected is None:
        return 1
    print(selected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
