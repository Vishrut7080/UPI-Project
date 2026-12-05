"""The comparison graphs are drawn from the saved reports into the folder given."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(importlib.util.find_spec("matplotlib") is None, reason="dev dependency matplotlib not installed")
def test_make_plots_writes_every_graph(tmp_path):
    spec = importlib.util.spec_from_file_location("make_plots", ROOT / "scripts" / "make_plots.py")
    make_plots = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_plots)
    assert make_plots.main(out_dir=tmp_path) == 0
    for name in make_plots.FILES:
        assert (tmp_path / name).stat().st_size > 10_000
