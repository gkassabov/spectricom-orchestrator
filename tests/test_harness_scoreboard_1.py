"""[HARNESS-SCOREBOARD-CASES-1] [HARNESS-SCOREBOARD-PLAN-1] [HARNESS-SCOREBOARD-SCORE-1] [GRADER-COST-WEIGHTS-1]
HX-6 + HX-10 (George 2026-12-14 20:14 ET E-5, D-S7CORE84-06; S7-CORE-85 Lane ORCH). scripts/harness_scoreboard.py —
read-only, model-free; tmp_path only (a scratch git repo, logs, done briefs, plan / results / grading files).
  HS-1  cases: a passed + merged route log → one case: base / head, its done brief's model / effort, its added and
        modified test files as checks (a deleted test and a source file are not checks); a failed route is not a case
  HS-2  a merged route with no test file is skipped and said; --last caps the cases, newest first
  HS-3  plan: baseline from the executor defaults; each variant differs from it in exactly one key; a --vary value
        equal to the baseline adds nothing; cases × variants × attempts specs with the executor env; unknown key → 2
  HS-4  score: pass rate first, then cost; the winner needs every planned attempt recorded
  HS-5  HX-10 weights: at an equal pass rate, one missed error (3) ranks below two false alarms (2)
  HS-6  HX-10 critical list: an attempt missing one of its agent's critical errors fails outright; the variant is
        CRITICAL and cannot win, even with the better pass rate
  HS-7  grading refused unless missed_error > false_alarm > 0 and critical_errors is {agent: [ids]}; the shipped
        config/harness-grading.json loads with an empty critical list
  HS-8  RERUN DUE when the plan's baseline model is not today's executor default
  HS-9  CLI: cases / plan / score end to end on scratch files; nothing written but --out
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import harness_scoreboard as hs  # noqa: E402
import canon_assert  # noqa: E402


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "cmp"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    (repo / "src").mkdir()
    (repo / "src" / "a.ts").write_text("a\n")
    (repo / "src" / "__tests__").mkdir()
    (repo / "src" / "__tests__" / "old.test.ts").write_text("old\n")
    (repo / "src" / "__tests__" / "gone.test.ts").write_text("gone\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.ts").write_text("a2\n")
    (repo / "src" / "__tests__" / "old.test.ts").write_text("old2\n")
    (repo / "src" / "__tests__" / "new-1.test.ts").write_text("new\n")
    (repo / "src" / "__tests__" / "gone.test.ts").unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "route")
    head = git(repo, "rev-parse", "HEAD")
    (repo / "src" / "b.ts").write_text("b\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "no tests")
    head2 = git(repo, "rev-parse", "HEAD")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"cmp": {"project_dir": str(repo), "log_subdir": "cmp"}}}))
    logs = tmp_path / "logs" / "cmp"
    logs.mkdir(parents=True)

    def log(stem, ts, b, h, ok=True):
        (logs / ("orch-%s-%s.log" % (stem, ts))).write_text(
            "🔀 Merged orch-mp-%s → main (%s → %s)\n🏁 FINAL STATUS: %s\n" % (stem, b[:7], h[:7],
                                                                           "passed" if ok else "failed"))
    log("00r1-route-bundle-1", "20261214-101000", base, head)
    log("00r2-no-tests-bundle-1", "20261214-111000", head, head2)
    log("00r3-red-bundle-1", "20261214-121000", head, head2, ok=False)
    done = tmp_path / "done"
    done.mkdir()
    (done / "00r1-route-bundle-1.md").write_text("#!queue model=claude-opus-5-5 effort=xhigh repo=cmp\n\n# r1\n")
    return {"cfg": cfg, "logs": tmp_path / "logs", "done": done, "base": base, "head": head, "tmp": tmp_path}


def run_cases(w, **kw):
    return hs.cases("cmp", config=w["cfg"], log_dir=w["logs"], done_dir=w["done"], **kw)


def test_hs1_a_merged_route_is_a_case_with_its_test_checks(world):
    got, skipped = run_cases(world)
    assert [c["case"] for c in got] == ["00r1-route-bundle-1"]
    c = got[0]
    assert c["base"].startswith(world["base"][:7]) and c["head"].startswith(world["head"][:7])
    assert c["checks"] == ["src/__tests__/new-1.test.ts", "src/__tests__/old.test.ts"]
    assert c["recorded"] == {"model": "claude-opus-5-5", "effort": "xhigh"} and c["brief"].endswith("00r1-route-bundle-1.md")
    assert not any("00r3" in s for s in skipped), "a failed route is not read at all"


def test_hs2_no_test_file_is_skipped_and_last_caps(world):
    got, skipped = run_cases(world)
    assert any(s.startswith("00r2-no-tests-bundle-1: no test file") for s in skipped)
    got, _ = run_cases(world, last=0)
    assert got == []


CASES = [{"case": "c1", "repo": "cmp", "base": "b1", "head": "h1", "brief": None, "checks": ["t1.test.ts"]},
         {"case": "c2", "repo": "cmp", "base": "b2", "head": "h2", "brief": None, "checks": ["t2.test.ts"]}]


def test_hs3_plan_one_variable_at_a_time():
    base = hs.baseline()
    assert base == {"model": canon_assert.DEFAULT_EXECUTOR_MODEL, "effort": canon_assert.DEFAULT_EXECUTOR_EFFORT,
                    "posture": "repo", "workers": "config"}
    vary = hs._pairs(["model=m-a,m-b", "effort=%s" % base["effort"], "workers=4", "posture=lean.md"], True)
    doc = hs.plan(CASES, base, vary, attempts=3)
    assert doc["variants"] == ["baseline", "model=m-a", "model=m-b", "posture=lean.md", "workers=4"]
    assert len(doc["specs"]) == 2 * 5 * 3
    for s in doc["specs"]:
        v = {"model": s["env"][canon_assert.EXECUTOR_ENV["model"]], "effort": s["env"][canon_assert.EXECUTOR_ENV["effort"]],
             "posture": s["posture"], "workers": s["workers"]}
        assert sum(v[k] != base[k] for k in hs.KEYS) == (0 if s["variant"] == "baseline" else 1)
    assert doc["specs"][0]["attempt_id"] == "c1|baseline|1"
    with pytest.raises(hs.Bad):
        hs._pairs(["temperature=0"], True)
    with pytest.raises(hs.Bad):
        hs.plan(CASES, base, {}, attempts=0)


def G(missed=3, alarm=1, crit=None):
    return {"missed_error": float(missed), "false_alarm": float(alarm), "critical_errors": crit or {}}


def rec(aid, passed=2, failed=0, cost=1.0, missed=(), alarms=0, agent=None):
    return {"attempt_id": aid, "checks": {"passed": passed, "failed": failed}, "cost": cost, "missed": list(missed),
            "false_alarms": alarms, "agent": agent}


def two_variant_plan(attempts=2):
    return hs.plan(CASES[:1], hs.baseline(), {"model": ["m-a"]}, attempts=attempts)


def test_hs4_pass_rate_then_cost():
    p = two_variant_plan()
    r = [rec("c1|baseline|1", cost=5), rec("c1|baseline|2", failed=1, cost=5),
         rec("c1|model=m-a|1", cost=9), rec("c1|model=m-a|2", cost=9)]
    doc = hs.score(p, r, G())
    assert [x["variant"] for x in doc["rows"]] == ["model=m-a", "baseline"] and doc["winner"] == "model=m-a"
    r = [rec("c1|baseline|1", cost=5), rec("c1|baseline|2", cost=5),
         rec("c1|model=m-a|1", cost=9), rec("c1|model=m-a|2", cost=9)]
    assert hs.score(p, r, G())["winner"] == "baseline", "equal pass rate: the cheaper wins"
    assert hs.score(p, r[:3], G())["winner"] == "baseline"
    assert hs.score(p, r[2:3], G())["winner"] is None, "no variant with every attempt recorded"


def test_hs5_a_missed_error_weighs_more_than_false_alarms():
    p = two_variant_plan(attempts=1)
    r = [rec("c1|baseline|1", missed=["dose-missed"], cost=1), rec("c1|model=m-a|1", alarms=2, cost=9)]
    doc = hs.score(p, r, G(3, 1))
    assert [(x["variant"], x["weighted_error"]) for x in doc["rows"]] == [("model=m-a", 2.0), ("baseline", 3.0)]
    assert doc["winner"] == "model=m-a"


def test_hs6_a_critical_miss_fails_outright_and_cannot_win():
    p = two_variant_plan(attempts=2)
    g = G(crit={"message-agent": ["crisis-not-escalated"]})
    r = [rec("c1|baseline|1", agent="message-agent", missed=["crisis-not-escalated"]),
         rec("c1|baseline|2", agent="message-agent"),
         rec("c1|model=m-a|1", agent="message-agent", failed=1), rec("c1|model=m-a|2", agent="message-agent", failed=1)]
    doc = hs.score(p, r, g)
    base = next(x for x in doc["rows"] if x["variant"] == "baseline")
    assert base["passes"] == 1 and base["critical"] == ["crisis-not-escalated"]
    assert doc["rows"][-1]["variant"] == "baseline" and doc["winner"] == "model=m-a"
    assert hs.critical_errors("message-agent", g) == ["crisis-not-escalated"] and hs.critical_errors(None, g) == []


@pytest.mark.parametrize("body", [
    {"weights": {"missed_error": 1, "false_alarm": 1}, "critical_errors": {}},
    {"weights": {"missed_error": 1, "false_alarm": 3}, "critical_errors": {}},
    {"weights": {"missed_error": 3, "false_alarm": 0}, "critical_errors": {}},
    {"weights": {"missed_error": "x", "false_alarm": 1}, "critical_errors": {}},
    {"weights": {"missed_error": 3, "false_alarm": 1}, "critical_errors": {"a": "not-a-list"}},
    {"critical_errors": {}},
])
def test_hs7_grading_refused_unless_valid(tmp_path, body):
    f = tmp_path / "g.json"
    f.write_text(json.dumps(body))
    with pytest.raises(hs.Bad):
        hs.grading(f)


def test_hs7_shipped_grading_loads():
    g = hs.grading(hs.GRADING)
    assert g["missed_error"] > g["false_alarm"] > 0 and g["critical_errors"] == {}


def test_hs8_rerun_due_on_a_model_change():
    p = two_variant_plan(attempts=1)
    r = [rec("c1|baseline|1"), rec("c1|model=m-a|1")]
    assert hs.score(p, r, G())["rerun"] is None
    p["baseline"]["model"] = "claude-older-4"
    assert hs.score(p, r, G())["rerun"].startswith("RERUN DUE — the plan's baseline model claude-older-4")


def test_hs9_cli_end_to_end(world, monkeypatch, capsys):
    monkeypatch.setattr(hs, "REPOS_CONFIG", world["cfg"])
    monkeypatch.setattr(hs, "LOG_DIR", world["logs"])
    monkeypatch.setattr(hs, "DONE_DIR", world["done"])
    t = world["tmp"]
    assert hs.main(["cases", "--repo", "cmp", "--out", str(t / "cases.json")]) == 0
    assert hs.main(["plan", "--cases", str(t / "cases.json"), "--vary", "effort=max", "--attempts", "1",
                    "--out", str(t / "plan.json")]) == 0
    plan_doc = json.loads((t / "plan.json").read_text())
    ids = [s["attempt_id"] for s in plan_doc["specs"]]
    (t / "res.jsonl").write_text("\n".join(json.dumps(rec(a)) for a in ids) + "\n")
    capsys.readouterr()
    assert hs.main(["score", "--plan", str(t / "plan.json"), "--results", str(t / "res.jsonl")]) == 0
    out = capsys.readouterr().out
    assert "HARNESS SCOREBOARD — score (weights missed 3 · false alarm 1)" in out and "winner: baseline" in out
    (t / "empty.jsonl").write_text("")
    assert hs.main(["score", "--plan", str(t / "plan.json"), "--results", str(t / "empty.jsonl")]) == 1
    assert hs.main(["plan", "--cases", str(t / "nope.json")]) == 2
    assert sorted(p.name for p in t.iterdir() if p.is_file()) == ["cases.json", "empty.jsonl", "plan.json",
                                                                   "repos.yaml", "res.jsonl"]
