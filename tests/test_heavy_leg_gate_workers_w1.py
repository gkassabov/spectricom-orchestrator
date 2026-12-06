"""[HEAVY-LEG-GATE-WORKERS-1] W-1 (D-S7CORE73-17, George 2026-12-05 18:34 ET "yes."): scripts/heavy_leg.py caps a
vitest leg beside a live route / gate to `heavy_leg.gate_workers` from config/repos.yaml (shipped 4) while MemAvailable
stays at or above admission.min_mem_available_gib (shipped 6 GiB), and to GATE_WORKERS (2) below that floor, when
MemAvailable cannot be read, or when the config names no usable value. Tmp config, tmp meminfo, tmp queue-state and a
tmp lock only — never the daemon's state."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

KIB_PER_GIB = 1024 * 1024


def meminfo(tmp: Path, gib) -> Path:
    p = tmp / "meminfo"
    lines = ["MemTotal:       26672088 kB"]
    if gib is not None:
        lines.append("MemAvailable:   %d kB" % int(gib * KIB_PER_GIB))
    p.write_text("\n".join(lines) + "\n")
    return p


def config(tmp: Path, gate_workers="absent", floor="absent") -> Path:
    cfg = {"repos": {}}
    if gate_workers != "absent":
        cfg["heavy_leg"] = {"gate_workers": gate_workers}
    if floor != "absent":
        cfg["admission"] = {"max_concurrent_routes": 1, "min_mem_available_gib": floor}
    p = tmp / "repos.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


# ── R · the resolver ──────────────────────────────────────────────────────────────────────────────────────────────
def test_r1_configured_workers_above_the_floor(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, 4, 6), meminfo(tmp_path, 20))
    assert n == 4, why
    assert "heavy_leg.gate_workers 4" in why and "MemAvailable 20.0 GiB" in why


def test_r2_below_the_floor_falls_back_to_two(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, 4, 6), meminfo(tmp_path, 5))
    assert n == heavy_leg.GATE_WORKERS == 2, why
    assert "MemAvailable 5.0 GiB < 6 GiB" in why


def test_r3_the_floor_is_admissions_own(tmp_path):
    assert heavy_leg.resolve_gate_workers(config(tmp_path, 4, 10), meminfo(tmp_path, 8))[0] == 2
    assert heavy_leg.resolve_gate_workers(config(tmp_path, 4, 10), meminfo(tmp_path, 12))[0] == 4
    # no admission block: the shipped default floor (6), as admission.py's DEFAULT_MIN_MEM_AVAILABLE_GIB
    assert heavy_leg.resolve_gate_workers(config(tmp_path, 4), meminfo(tmp_path, 5.9))[0] == 2
    assert heavy_leg.resolve_gate_workers(config(tmp_path, 4), meminfo(tmp_path, 6))[0] == 4


def test_r4_memavailable_unreadable_falls_back(tmp_path):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, 4, 6), meminfo(tmp_path, None))
    assert n == 2 and "unreadable" in why
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, 4, 6), tmp_path / "no-such-meminfo")
    assert n == 2 and "unreadable" in why


@pytest.mark.parametrize("bad", [0, -1, "4", True, 2.5, None, "absent"])
def test_r5_no_usable_value_is_two(tmp_path, bad):
    n, why = heavy_leg.resolve_gate_workers(config(tmp_path, bad, 6), meminfo(tmp_path, 20))
    assert n == 2, (bad, why)


def test_r6_missing_or_broken_config_is_two(tmp_path):
    assert heavy_leg.resolve_gate_workers(tmp_path / "none.yaml", meminfo(tmp_path, 20))[0] == 2
    (tmp_path / "broken.yaml").write_text("heavy_leg: [unclosed\n")
    assert heavy_leg.resolve_gate_workers(tmp_path / "broken.yaml", meminfo(tmp_path, 20))[0] == 2


def test_r7_an_explicit_gate_workers_still_meets_the_floor(tmp_path):
    cfg = config(tmp_path, 4, 6)
    assert heavy_leg.resolve_gate_workers(cfg, meminfo(tmp_path, 20), asked=3)[0] == 3
    assert heavy_leg.resolve_gate_workers(cfg, meminfo(tmp_path, 5), asked=3)[0] == 2
    assert heavy_leg.resolve_gate_workers(cfg, meminfo(tmp_path, 5), asked=1)[0] == 1   # at or under 2: kept


# ── C · the leg (heavy_leg.py run, a fake vitest that records its argv) ─────────────────────────────────────────────
def fake_vitest(tmp: Path) -> Path:
    p = tmp / "bin" / "vitest"
    p.parent.mkdir(exist_ok=True)
    p.write_text("#!%s\nimport json, os, sys\nopen(os.environ['HL_OUT'], 'w').write(json.dumps(sys.argv[1:]))\n"
                 % sys.executable)
    p.chmod(0o755)
    return p


def qstate(tmp: Path, live: bool) -> Path:
    q = tmp / "queue-state.json"
    st = {"current_batch": None, "full_gate_running": None}
    if live:
        (tmp / "orch.log").write_text("Firing Toni\n")
        st["current_batch"] = {"file": "1246-x.md", "log_file": str(tmp / "orch.log")}
    q.write_text(json.dumps(st))
    return q


def leg(tmp: Path, q: Path, cfg: Path, mem: Path, *cmd):
    env = dict(os.environ, HL_OUT=str(tmp / "argv.json"))
    env.pop("HEAVY_LOCK", None)
    r = subprocess.run([sys.executable, str(HL), "run", "--state", str(tmp / "s.json"), "--lock", str(tmp / "heavy.lock"),
                        "--lock-wait", "1", "--queue-state", str(q), "--watch-every", "0.2", "--config", str(cfg),
                        "--meminfo", str(mem), "--", *cmd], capture_output=True, text=True, env=env, timeout=60)
    return r, json.loads((tmp / "argv.json").read_text()), json.loads((tmp / "s.json").read_text())


def test_c1_live_route_above_the_floor_caps_to_four(tmp_path):
    v = fake_vitest(tmp_path)
    r, argv, st = leg(tmp_path, qstate(tmp_path, True), config(tmp_path, 4, 6), meminfo(tmp_path, 20),
                      str(v), "run", "--maxWorkers=10", "x.test.ts")
    assert r.returncode == 0, r
    assert argv == ["run", "--maxWorkers=4", "x.test.ts"]
    assert st["gate_workers"] == 4
    assert any("heavy_leg.gate_workers 4" in ln for ln in st["lines"]), st["lines"]


def test_c2_live_route_below_the_floor_caps_to_two(tmp_path):
    v = fake_vitest(tmp_path)
    r, argv, st = leg(tmp_path, qstate(tmp_path, True), config(tmp_path, 4, 6), meminfo(tmp_path, 5),
                      str(v), "run", "x.test.ts")
    assert r.returncode == 0, r
    assert argv == ["run", "--maxWorkers=2", "x.test.ts"]
    assert st["gate_workers"] == 2
    assert any("< 6 GiB" in ln for ln in st["lines"]), st["lines"]


def test_c3_idle_is_not_capped(tmp_path):
    v = fake_vitest(tmp_path)
    r, argv, st = leg(tmp_path, qstate(tmp_path, False), config(tmp_path, 4, 6), meminfo(tmp_path, 20),
                      str(v), "run", "--maxWorkers", "10", "x.test.ts")
    assert r.returncode == 0, r
    assert argv == ["run", "--maxWorkers", "10", "x.test.ts"]
    assert "gate_workers" not in st


# ── S · the shipped values (the ruling, pinned) ─────────────────────────────────────────────────────────────────────
def test_s1_shipped_config_says_four_above_six_gib():
    cfg = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))
    assert cfg["heavy_leg"]["gate_workers"] == 4
    assert cfg["admission"]["min_mem_available_gib"] == 6
    assert heavy_leg.CONFIG == ROOT / "config" / "repos.yaml"
    assert heavy_leg.GATE_WORKERS == 2
