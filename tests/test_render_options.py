"""Guard against accidental X-ray (ModelTransparency=true) in benchmark renders."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_benchmarks_do_not_enable_model_transparency():
    for rel in ("scripts/bench_winter_pavilion.py", "scripts/bench_gazebo.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert '"MaterialTransparency": True' in text, rel
        assert '"ModelTransparency": False' in text, rel
        assert '"ModelTransparency": True' not in text, rel


def test_winter_pavilion_results_record_opaque_model_render():
    import json
    data = json.loads((ROOT / "benchmarks" / "winter-pavilion" / "results.json").read_text(encoding="utf-8"))
    opts = data["result"]["transparency"]["rendering_options"]["options"]
    assert opts["MaterialTransparency"] is True
    assert opts["ModelTransparency"] is False
