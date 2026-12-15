"""Tests for scripts/check_plugin_pin.py (offline: PyPI lookups are stubbed)."""

import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_plugin_pin.py"
_spec = importlib.util.spec_from_file_location("check_plugin_pin", _SCRIPT)
check_plugin_pin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_plugin_pin)


def _write_manifest(root: Path, rel: str, version: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"mcpServers": {"oc": {"command": "uvx", "args": [f"mcp-for-ocp-graphql=={version}"]}}}
        )
    )


def test_find_pins_scans_every_plugin_manifest(tmp_path):
    _write_manifest(tmp_path, "plugins/oc-platform-api/.mcp.json", "1.2.3")
    _write_manifest(tmp_path, "plugins/oc-platform-api/mcp.json", "1.2.3")
    _write_manifest(tmp_path, "plugins/other/.mcp.json", "1.0.0")
    (tmp_path / "plugins/other/plugin.json").write_text('{"version": "9.9.9"}')

    pins = check_plugin_pin.find_pins(tmp_path)

    assert pins == {
        "1.0.0": ["plugins/other/.mcp.json"],
        "1.2.3": ["plugins/oc-platform-api/.mcp.json", "plugins/oc-platform-api/mcp.json"],
    }


def test_main_passes_when_every_pin_is_on_pypi(tmp_path, capsys):
    _write_manifest(tmp_path, "plugins/p/.mcp.json", "1.2.3")

    code = check_plugin_pin.main(
        ["--root", str(tmp_path)], lookup=lambda v: check_plugin_pin.FOUND, sleep=lambda s: None
    )

    assert code == 0
    assert "1.2.3" in capsys.readouterr().out


def test_main_reports_missing_version_and_writes_report(tmp_path):
    _write_manifest(tmp_path, "plugins/p/.mcp.json", "1.2.3")
    report = tmp_path / "report.md"

    code = check_plugin_pin.main(
        ["--root", str(tmp_path), "--report", str(report)],
        lookup=lambda v: check_plugin_pin.MISSING,
        sleep=lambda s: None,
    )

    assert code == check_plugin_pin.EXIT_MISSING
    text = report.read_text()
    assert "mcp-for-ocp-graphql==1.2.3" in text
    assert "plugins/p/.mcp.json" in text


def test_main_retries_until_pypi_catches_up(tmp_path):
    _write_manifest(tmp_path, "plugins/p/.mcp.json", "1.2.3")
    answers = iter([check_plugin_pin.MISSING, check_plugin_pin.ERROR, check_plugin_pin.FOUND])
    sleeps = []

    code = check_plugin_pin.main(
        ["--root", str(tmp_path), "--attempts", "5", "--delay", "7"],
        lookup=lambda v: next(answers),
        sleep=sleeps.append,
    )

    assert code == 0
    assert sleeps == [7, 7]


def test_main_separates_lookup_errors_from_missing(tmp_path):
    _write_manifest(tmp_path, "plugins/p/.mcp.json", "1.2.3")

    code = check_plugin_pin.main(
        ["--root", str(tmp_path), "--attempts", "2"],
        lookup=lambda v: check_plugin_pin.ERROR,
        sleep=lambda s: None,
    )

    assert code == check_plugin_pin.EXIT_ERROR


def test_main_fails_when_no_pin_is_found(tmp_path):
    (tmp_path / "plugins").mkdir()

    code = check_plugin_pin.main(
        ["--root", str(tmp_path)], lookup=lambda v: check_plugin_pin.FOUND, sleep=lambda s: None
    )

    assert code == check_plugin_pin.EXIT_ERROR


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"urls": [{"filename": "x.whl"}]}, "FOUND"),
        ({"urls": []}, "MISSING"),
    ],
)
def test_classify_release_requires_files(payload, expected):
    assert check_plugin_pin.classify_release(payload) == getattr(check_plugin_pin, expected)
