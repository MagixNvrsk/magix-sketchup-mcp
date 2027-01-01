"""Unit tests for scripts/dev_call.py helpers (no SketchUp needed)."""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load_dev_call():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("dev_call", SCRIPTS / "dev_call.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_apply_options_sets_timeout_and_token_without_printing(monkeypatch, tmp_path, capsys):
    dc = _load_dev_call()
    monkeypatch.setattr(dc.config, "TIMEOUT", 60.0)
    monkeypatch.setattr(dc.config, "TOKEN", None)
    token_file = tmp_path / "auth_token"
    token_file.write_text("  " + "a" * 64 + "\n", encoding="utf-8")
    ns = SimpleNamespace(timeout=600.0, token_file=str(token_file), use_local_token=False)
    dc._apply_options(ns)
    assert dc.config.TIMEOUT == 600.0
    assert dc.config.TOKEN == "a" * 64
    captured = capsys.readouterr()
    assert "a" * 64 not in captured.out + captured.err


def test_apply_options_use_local_token(monkeypatch, tmp_path):
    dc = _load_dev_call()
    monkeypatch.setattr(dc.config, "TOKEN", None)
    token_file = tmp_path / "auth_token"
    token_file.write_text("b" * 64 + "\n", encoding="utf-8")
    monkeypatch.setattr(dc, "_local_token_path", lambda: token_file)
    dc._apply_options(SimpleNamespace(timeout=None, token_file=None, use_local_token=True))
    assert dc.config.TOKEN == "b" * 64


def test_apply_options_rejects_empty_or_missing_token_file(monkeypatch, tmp_path):
    dc = _load_dev_call()
    empty = tmp_path / "empty"
    empty.write_text(" \n", encoding="utf-8")
    with pytest.raises(SystemExit, match="empty"):
        dc._apply_options(SimpleNamespace(timeout=None, token_file=str(empty), use_local_token=False))
    missing = tmp_path / "missing"
    with pytest.raises(SystemExit, match="cannot read token file"):
        dc._apply_options(SimpleNamespace(timeout=None, token_file=str(missing), use_local_token=False))


def test_token_status_never_reveals_token(monkeypatch, tmp_path):
    dc = _load_dev_call()
    monkeypatch.setattr(dc, "_local_token_path", lambda: tmp_path / "absent")
    monkeypatch.setattr(dc.config, "TOKEN", None)
    assert "missing" in dc._token_status()
    monkeypatch.setattr(dc.config, "TOKEN", "c" * 64)
    assert dc._token_status() == "set"


def test_positive_float_validation():
    dc = _load_dev_call()
    assert dc._positive_float("12.5") == 12.5
    for bad in ("0", "-1", "nan", "inf", "abc"):
        with pytest.raises(argparse.ArgumentTypeError):
            dc._positive_float(bad)
