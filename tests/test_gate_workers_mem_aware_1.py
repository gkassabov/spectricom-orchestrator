"""[GATE-WORKERS-MEM-AWARE-1] Kanban 1458 (C-1; George 2026-12-11 09:20 ET "aligned with all E1-6"): a vitest leg run
through scripts/heavy_leg.py beside a live route / gate gets `heavy_leg.gate_workers_high` (shipped 8) workers while
MemAvailable >= `heavy_leg.gate_workers_high_gib` (shipped 10 GiB), `heavy_leg.gate_workers` (4) at or above the
admission floor (6 GiB), and 2 below. An explicit --gate-workers is read as before (W-1). Tmp config and tmp meminfo
only — never the machine's."""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

KIB_PER_GIB = 1024 * 1024
SHIPPED = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())


def meminfo(tmp: Path, gib) -> Path:
    p = tmp / "meminfo"
    lines = ["MemTotal:       26672088 kB"]
    if gib is not None:
        lines.append("MemAvailable:   %d kB" % int(gib * KIB_PER_GIB))
    p.write_text("\n".join(lines) + "\n")
    return p


def config(tmp: Path, high=8, high_gib=10, gate_workers=4, floor=6) -> Path:
    hl = {"gate_workers": gate_workers}
    if high is not None:
        hl["gate_workers_high"] = high
    if high_gib is not None:
        hl["gate_workers_high_gib"] = high_gib
    cfg = {"repos": {}, "heavy_leg": hl, "admission": {"max_concurrent_routes": 1, "min_mem_available_gib": floor}}
    p = tmp / "repos.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


@pytest.mark.parametrize("gib,want", [(24, 8), (10, 8), (9.9, 4), (8, 4), (6, 4), (5.9, 2), (1, 2)])
def test_gw1_three_tiers_by_memavailable(tmp_path, gib, want):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path), meminfo(tmp_path, gib))
    assert n == want, why
    if want == 8:
        assert "heavy_leg.gate_workers_high 8" in why and ">= 10 GiB" in why


def test_gw2_unreadable_meminfo_is_two(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path), meminfo(tmp_path, None))
    assert n == heavy_leg.GATE_WORKERS == 2 and "unreadable" in why


def test_gw3_no_high_keys_keeps_w1(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, high=None, high_gib=None), meminfo(tmp_path, 24))
    assert n == 4, why


@pytest.mark.parametrize("high_gib", ["ten", True, 4, None])
def test_gw4_unusable_high_floor_is_ignored(tmp_path, high_gib):
    """A high floor that is not a number, or sits below the admission floor, never lifts a leg to the high tier."""
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, high_gib=high_gib), meminfo(tmp_path, 24))
    assert n == 4, why


def test_gw5_explicit_gate_workers_read_as_before(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path), meminfo(tmp_path, 24), asked=3)
    assert n == 3 and "--gate-workers 3" in why
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path), meminfo(tmp_path, 5), asked=6)
    assert n == 2, why


def test_gw6_gate_workers_two_undoes_both(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, gate_workers=2), meminfo(tmp_path, 24))
    assert n == 2, why


def test_gw7_a_high_value_not_above_gate_workers_changes_nothing(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, high=3), meminfo(tmp_path, 24))
    assert n == 4, why


def test_gw8_shipped_config():
    hl = SHIPPED["heavy_leg"]
    assert (hl["gate_workers"], hl["gate_workers_high"], hl["gate_workers_high_gib"]) == (4, 8, 10)
    assert SHIPPED["admission"]["min_mem_available_gib"] == 6
