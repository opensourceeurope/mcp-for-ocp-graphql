#!/usr/bin/env python3
"""Check that every mcp-for-ocp-graphql version pinned in a plugin manifest is on PyPI.

The ose-ai marketplace serves the plugins from main, so a pin to a version PyPI does not
have gives every plugin user an MCP server that uvx cannot install.

Usage: scripts/check_plugin_pin.py [--root DIR] [--attempts N] [--delay SECONDS] [--report FILE]

Exit codes: 0 every pin is on PyPI, 1 a pinned version is missing, 2 PyPI could not be
checked or no pin was found. On exit 1 the --report file holds a markdown issue body.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

PACKAGE = "mcp-for-ocp-graphql"
PIN_RE = re.compile(re.escape(PACKAGE) + r"==([0-9A-Za-z.+_-]+)")

FOUND, MISSING, ERROR = "found", "missing", "error"
EXIT_MISSING, EXIT_ERROR = 1, 2


def find_pins(root: Path) -> dict[str, list[str]]:
    """Map each pinned version to the manifests under plugins/ that pin it."""
    pins: dict[str, list[str]] = {}
    for path in sorted((root / "plugins").rglob("*.json")):
        for version in PIN_RE.findall(path.read_text(encoding="utf-8")):
            pins.setdefault(version, []).append(path.relative_to(root).as_posix())
    return dict(sorted(pins.items()))


def classify_release(payload: dict) -> str:
    # A release can exist on PyPI with every file deleted, and uvx cannot install that.
    return FOUND if payload.get("urls") else MISSING


def pypi_lookup(version: str) -> str:
    url = f"https://pypi.org/pypi/{PACKAGE}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return classify_release(json.load(resp))
    except urllib.error.HTTPError as exc:
        return MISSING if exc.code == 404 else ERROR
    except (urllib.error.URLError, TimeoutError, ValueError):
        return ERROR


def render_report(missing: dict[str, list[str]]) -> str:
    lines = [f"These plugin manifests pin a version of `{PACKAGE}` that PyPI does not have:", ""]
    for version, files in missing.items():
        lines.append(f"- `{PACKAGE}=={version}`, pinned in " + ", ".join(f"`{f}`" for f in files))
    lines += [
        "",
        "The marketplace serves the plugin from `main`, so every plugin user gets an MCP "
        "server that uvx cannot install until the version is published.",
    ]
    return "\n".join(lines) + "\n"


def main(
    argv: list[str] | None = None,
    lookup: Callable[[str], str] = pypi_lookup,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--delay", type=float, default=20)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)

    pins = find_pins(args.root)
    if not pins:
        print(f"ERROR: no {PACKAGE}==<version> pin found under plugins/", file=sys.stderr)
        return EXIT_ERROR

    status: dict[str, str] = {}
    pending = list(pins)
    for attempt in range(1, args.attempts + 1):
        for version in pending:
            status[version] = lookup(version)
        pending = [v for v in pending if status[v] != FOUND]
        if not pending:
            break
        if attempt < args.attempts:
            print(f"not on PyPI yet: {', '.join(pending)}; retrying in {args.delay:g}s")
            sleep(args.delay)

    for version, files in pins.items():
        print(f"{PACKAGE}=={version}: {status[version]} ({', '.join(files)})")

    missing = {v: pins[v] for v in pins if status[v] == MISSING}
    if missing:
        if args.report:
            args.report.write_text(render_report(missing), encoding="utf-8")
        return EXIT_MISSING
    if any(status[v] == ERROR for v in pins):
        print("ERROR: PyPI could not be checked", file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
