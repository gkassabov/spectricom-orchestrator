"""[HEAVY-LEG-REFUSE-RELATED-1] U-1 (D-S7CORE70-04, George 2026-12-02 16:26 ET "u1 confirmed") enforced by
scripts/heavy_leg.py: on E1 a pre-READY dry run is tsc + the change's own new tests + eslint on changed files — no
`vitest related` set and no suite-wide sweep; the route gate runs the related set once. A `vitest related` leg or a
whole-suite vitest leg is refused (exit 6, the rule id printed) unless --gate-call marks it as a gate's own run.
Tmp dirs, a tmp lock and a tmp queue-state only; never the live heavy.lock, queue or daemon state."""
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

RULE = "D-S7CORE70-04 U-1"
KINDS = ("route-gate", "full-gate", "nightly", "on-demand-full-gate")


def fake_vitest(tmp: Path) -> Path:
    """An executable named `vitest` that records its argv to $HL_OUT."""
    p = tmp / "bin" / "vitest"
    p.parent.mkdir(exist_ok=True)
    p.write_text("#!%s\nimport json, os, sys\nopen(os.environ['HL_OUT'], 'w').write(json.dumps(sys.argv[1:]))\n"
                 % sys.executable)
    p.chmod(0o755)
    return p


def qstate(tmp: Path) -> Path:
    q = tmp / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    return q


def run(tmp: Path, *args):
    env = dict(os.environ, HL_OUT=str(tmp / "argv.json"))
    env.pop("HEAVY_LOCK", None)
    return subprocess.run([sys.executable, str(HL), *args], capture_output=True, text=True, env=env, timeout=60)


def base(tmp: Path, *extra):
    return ("run", "--state", str(tmp / "s.json"), "--lock", str(tmp / "heavy.lock"), "--lock-wait", "1",
            "--queue-state", str(qstate(tmp)), "--queue-dir", str(tmp / "queue"), "--watch-every", "0.2", *extra)


def state(tmp: Path) -> dict:
    return json.loads((tmp / "s.json").read_text())


def refused_by_u1(tmp: Path, r) -> None:
    assert r.returncode == 6, r
    assert not (tmp / "argv.json").exists(), "the leg ran"
    st = state(tmp)
    assert st["state"] == "refused" and RULE in st["lines"][-1], st
    assert RULE in r.stdout, r.stdout


# ── R · refused: a pre-READY related leg, a whole-suite leg ─────────────────────────────────────────────────────────
def test_r1_pre_ready_related_is_refused_with_the_rule_id(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "related", "--run", "--maxWorkers=2", "src/a.ts", "src/b.ts")
    refused_by_u1(tmp_path, r)
    assert "vitest related" in state(tmp_path)["lines"][-1]
    print("[R1]", r.stdout.strip()[:200])


def test_r2_related_from_a_files_list_is_refused(tmp_path):
    v = fake_vitest(tmp_path)
    (tmp_path / "list.txt").write_text("src/a.ts\nsrc/b.ts\n")
    r = run(tmp_path, *base(tmp_path, "--files-from", str(tmp_path / "list.txt"), "--priority", "refill"),
            "--", str(v), "related", "--run", "{files}")
    refused_by_u1(tmp_path, r)


def test_r3_whole_suite_without_a_gate_call_is_refused(tmp_path):
    v = fake_vitest(tmp_path)
    for cmd in ([str(v), "run"], [str(v)]):
        r = run(tmp_path, *base(tmp_path, "--whole-suite"), "--", *cmd)
        refused_by_u1(tmp_path, r)
        assert "whole-suite" in state(tmp_path)["lines"][-1]


def test_r4_refused_before_any_lock_wait(tmp_path):
    """The refusal comes first: a held heavy.lock is never waited on for a leg U-1 refuses (exit 6, not 4)."""
    v = fake_vitest(tmp_path)
    fd = os.open(str(tmp_path / "heavy.lock"), os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        r = run(tmp_path, *base(tmp_path), "--", str(v), "related", "--run", "src/a.ts")
    finally:
        os.close(fd)
    refused_by_u1(tmp_path, r)


# ── G · a gate's own run passes, marked ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
def test_g1_each_gate_call_runs_related_and_whole_suite(tmp_path, kind):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path, "--gate-call", kind), "--", str(v), "related", "--run", "src/a.ts")
    assert r.returncode == 0, r
    assert json.loads((tmp_path / "argv.json").read_text()) == ["related", "--run", "src/a.ts"]
    assert state(tmp_path)["gate_call"] == kind
    (tmp_path / "argv.json").unlink()
    r = run(tmp_path, *base(tmp_path, "--whole-suite", "--gate-call", kind), "--", str(v), "run")
    assert r.returncode == 0, r
    assert json.loads((tmp_path / "argv.json").read_text()) == ["run"]
    assert state(tmp_path)["gate_call"] == kind


def test_g2_an_unknown_gate_call_is_usage_and_nothing_runs(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path, "--gate-call", "lane"), "--", str(v), "related", "--run", "src/a.ts")
    assert r.returncode == 2, r
    assert not (tmp_path / "argv.json").exists()


# ── L · the lean dry run's own legs still run ───────────────────────────────────────────────────────────────────────
def test_l1_own_new_tests_tsc_and_eslint_legs_run(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "run", "--maxWorkers=2", "src/__tests__/new.test.ts")
    assert r.returncode == 0, r
    assert json.loads((tmp_path / "argv.json").read_text()) == ["run", "--maxWorkers=2", "src/__tests__/new.test.ts"]
    for stand_in in ("print('tsc stand-in')", "print('eslint stand-in')"):
        r = run(tmp_path, *base(tmp_path), "--", sys.executable, "-c", stand_in)
        assert r.returncode == 0, r
        assert "gate_call" not in state(tmp_path)


# ── O · the orchestrator's own gate, full-gate and nightly paths are untouched ────────────────────────────────────
def test_o1_no_orchestrator_path_runs_through_heavy_leg(tmp_path):
    """The route gate, `full-gate` and the 02:30 nightly are orchestrator.py / queue_daemon.py code; none of them (nor
    any other orchestrator script) calls heavy_leg.py, so the U-1 refusal cannot reach them.
    [RULE #8 re-pin, route 00000mc2r — Kanban 1501 / 1502 / 1503] Two lane / local-model CLIs import heavy_leg as a
    LIBRARY by design (one gate reader, one wide-grep / pattern-kill judge, one stop): scripts/gate_hold.py and
    scripts/lane_proc.py. They are named exactly (any other script naming heavy_leg still fails); they never reach the
    U-1 path (no cmd_run / u1_ / main / `heavy_leg.py` run); and no other orchestrator script names them, so the gate
    paths reach heavy_leg neither directly nor through them."""
    mine = HL.resolve()
    files = [p for p in [*ROOT.glob("*.py"), *(ROOT / "scripts").rglob("*.py"), *(ROOT / "scripts").rglob("*.sh"),
                         *(ROOT / "agents").rglob("*.py")] if p.resolve() != mine]
    names = {p.name for p in files}
    assert {"orchestrator.py", "queue_daemon.py", "prefire.py"} <= names, sorted(names)
    text = {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8", errors="replace") for p in files}
    library_users = {"scripts/gate_hold.py", "scripts/lane_proc.py"}
    hits = sorted(k for k, t in text.items() if "heavy_leg" in t)
    assert hits == sorted(library_users), hits
    for k in sorted(library_users):
        for word in ("cmd_run", "u1_refusal", "u1_file_count", "heavy_leg.main", "heavy_leg.py"):
            assert word not in text[k], (k, word)
    users = [k for k, t in text.items() if k not in library_users
             and any(Path(u).stem in t for u in library_users)]
    assert users == [], users


def test_o2_the_switch_and_the_kinds(tmp_path):
    assert heavy_leg.U1_ON_E1 is True
    assert heavy_leg.GATE_CALLS == KINDS
    assert heavy_leg.U1_RULE == RULE and heavy_leg.EXIT_U1 == 6
