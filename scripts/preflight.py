#!/usr/bin/env python
"""One-command preflight for magix-sketchup-mcp.

Default (offline, seconds):
  - version consistency (VERSION / pyproject / __init__ / loader);
  - syntax compile of scripts/*.py and import of common modules;
  - dry-run validation of the Colosseum benchmark plan.

Optional:
  --tests   run Python pytest suite (tests/ -q);
  --live    run scripts/mcp_probe.py against the live SketchUp bridge
            (uses SKETCHUP_MCP_TOKEN or %APPDATA%/MCPforSketchUp/auth_token);
  --full    same as --tests --live.

Usage:
    python scripts/preflight.py
    python scripts/preflight.py --tests
    python scripts/preflight.py --full
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def check_versions() -> tuple[bool, str]:
    errors = []
    try:
        version = _read(ROOT / "VERSION").strip()
    except OSError as exc:
        return False, f"cannot read VERSION: {exc}"
    checks = {
        "pyproject.toml": re.search(r'(?m)^version\s*=\s*"([^"]+)"', _read(ROOT / "pyproject.toml")),
        "src/sketchup_mcp/__init__.py": re.search(r'__version__\s*=\s*"([^"]+)"', _read(ROOT / "src/sketchup_mcp/__init__.py")),
        "mcp_for_sketchup/mcp_for_sketchup.rb": re.search(r"ext\.version\s*=\s*['\"]([^'\"]+)['\"]", _read(ROOT / "mcp_for_sketchup/mcp_for_sketchup.rb")),
    }
    for label, match in checks.items():
        actual = match.group(1) if match else None
        if actual != version:
            errors.append(f"{label}: {actual!r} != VERSION {version!r}")
    if errors:
        return False, "; ".join(errors)
    return True, f"VERSION={version} matches pyproject / __init__ / loader"


def check_knowledge() -> tuple[bool, str]:
    """Синхронизация docs/knowledge-base.md и генерируемого MCP-промпта."""
    script = SCRIPTS / "knowledge_sync.py"
    if not script.exists():
        return False, "scripts/knowledge_sync.py not found"
    proc = subprocess.run([sys.executable, str(script), "--check"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")
    detail = (proc.stdout or proc.stderr or "").strip()
    if proc.returncode != 0:
        return False, detail[-400:] or f"exited {proc.returncode}"
    prefix = "[OK] knowledge: "
    if detail.startswith(prefix):
        detail = detail[len(prefix):]
    return True, detail or "knowledge base synced"


def check_kb() -> tuple[bool, str]:
    """Lazy file-based knowledge: index links, metadata, checked rules, AGENTS core."""
    script = SCRIPTS / "kb.py"
    if not script.exists():
        return False, "scripts/kb.py not found"
    proc = subprocess.run([sys.executable, str(script), "check"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")
    detail = (proc.stdout or proc.stderr or "").strip()
    if proc.returncode != 0:
        return False, detail[-400:] or f"exited {proc.returncode}"
    prefix = "[OK] kb: "
    if detail.startswith(prefix):
        detail = detail[len(prefix):]
    return True, detail or "lazy knowledge base ok"


def check_structure_profile() -> tuple[bool, str]:
    """Offline check: geometry_check knows the opt-in structure profile."""
    script = SCRIPTS / "geometry_check.py"
    if not script.exists():
        return False, "scripts/geometry_check.py not found"
    text = script.read_text(encoding="utf-8")
    missing = [token for token in ('"structure": {', "def evaluate_hierarchy(",
                                   "def evaluate_scene_attributes(") if token not in text]
    if missing:
        return False, "missing " + ", ".join(missing)
    return True, "profile structure and evaluate_hierarchy present"


def check_compile() -> tuple[bool, str]:
    errors = []
    files = sorted(SCRIPTS.glob("*.py"))
    for file in files:
        try:
            compile(file.read_text(encoding="utf-8-sig"), str(file), "exec")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{file.name}: {exc}")
    # Verify that shared modules import cleanly in a fresh interpreter.
    probe = (
        "import sys; sys.path.insert(0, 'scripts'); sys.path.insert(0, 'src'); "
        "import mcp_common, mcp_bench_common; print('imports ok')"
    )
    proc = subprocess.run([sys.executable, "-c", probe], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        errors.append("import mcp_common/mcp_bench_common failed: " + (proc.stderr or proc.stdout).strip()[:300])
    if errors:
        return False, "; ".join(errors)
    return True, f"{len(files)} script(s) compile; shared imports ok"


def check_dry_run() -> tuple[bool, str]:
    scripts = [SCRIPTS / "bench_colosseum.py", SCRIPTS / "bench_taj_mahal.py",
               SCRIPTS / "bench_gazebo.py", SCRIPTS / "bench_winter_pavilion.py",
               SCRIPTS / "bench_gazebo_final.py"]
    summaries = []
    errors = []
    checked = 0
    for script in scripts:
        if not script.exists():
            continue
        checked += 1
        proc = subprocess.run([sys.executable, str(script), "--dry-run"], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            errors.append(f"{script.name}: exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}")
            continue
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            errors.append(f"{script.name}: output is not JSON: {exc}")
            continue
        if not payload.get("ok"):
            errors.append(f"{script.name}: ok=false")
            continue
        levels = payload.get("levels", {})
        summary = ", ".join(f"{k}:{v.get('parts')} parts" for k, v in levels.items())
        summaries.append(f"{script.name} ok=true ({summary})")
    if not checked:
        return True, "benchmark scripts not found (skipped)"
    if errors:
        return False, "; ".join(errors)
    return True, "; ".join(summaries)


def _token_env() -> tuple[dict, str | None]:
    env = os.environ.copy()
    if env.get("SKETCHUP_MCP_TOKEN", "").strip():
        return env, None
    appdata = env.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    token_path = Path(appdata) / "MCPforSketchUp" / "auth_token"
    if token_path.exists():
        token = token_path.read_text(encoding="utf-8-sig").strip()
        if token:
            env["SKETCHUP_MCP_TOKEN"] = token
            return env, None
    return env, "SKETCHUP_MCP_TOKEN is not set and auth_token file was not found"


def check_tests() -> tuple[bool, str]:
    proc = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")
    tail = "\n".join((proc.stdout or "").strip().splitlines()[-4:])
    if proc.returncode != 0:
        return False, f"pytest exited {proc.returncode}:\n{tail or proc.stderr.strip()[-400:]}"
    return True, tail.strip() or "pytest ok"


def check_live() -> tuple[bool, str]:
    env, err = _token_env()
    if err:
        return False, err
    probe = SCRIPTS / "mcp_probe.py"
    if not probe.exists():
        return False, "scripts/mcp_probe.py not found"
    proc = subprocess.run([sys.executable, str(probe), "--active-model-only"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", env=env)
    if proc.returncode != 0:
        return False, f"live probe failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()[-300:]}"
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return False, f"probe output is not JSON: {exc}"
    return True, (f"SketchUp {data.get('sketchup')}, model={data.get('model_title')!r}, "
                  f"entities={data.get('entity_count')}, modified={data.get('model_modified')}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tests", action="store_true", help="run Python pytest suite")
    parser.add_argument("--live", action="store_true", help="run live SketchUp probe")
    parser.add_argument("--full", action="store_true", help="same as --tests --live")
    parser.add_argument("--geometry", action="store_true",
                        help="run live geometry_check on --geometry-profile (may FAIL on a model with defects)")
    parser.add_argument("--geometry-profile", default="winter-pavilion")
    args = parser.parse_args()

    checks = [("versions", check_versions), ("knowledge", check_knowledge),
              ("kb", check_kb), ("structure", check_structure_profile),
              ("compile", check_compile), ("dry-run", check_dry_run)]
    if args.tests or args.full:
        checks.append(("pytest", check_tests))
    if args.live or args.full:
        checks.append(("live", check_live))
    if args.geometry:
        def check_geometry() -> tuple[bool, str]:
            script = SCRIPTS / "geometry_check.py"
            if not script.exists():
                return False, "scripts/geometry_check.py not found"
            env, err = _token_env()
            if err:
                return False, err
            proc = subprocess.run([sys.executable, str(script), "--profile", args.geometry_profile],
                                  cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env)
            tail = (proc.stdout or proc.stderr or "").strip().splitlines()
            summary = tail[-1] if tail else f"exited {proc.returncode}"
            return proc.returncode == 0, summary[-400:]
        checks.append(("geometry", check_geometry))

    failed = 0
    for name, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"exception: {exc}"
        print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")
        if not ok:
            failed += 1
    print(f"Preflight: {len(checks) - failed}/{len(checks)} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
