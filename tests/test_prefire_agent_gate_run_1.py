"""[PREFIRE-AGENT-GATE-RUN-1] L-802 (e9r–e12 practice-stamp ask in shared writers → red main 2026-12-13 00:19–02:08,
agent-write-gate-1 P-B5); S7-CORE-82 OPX-5 gate missing "agent-gate tests for shared writers"; RA-3 (George 2026-11-28
10:13 ET "yes on ra 1-8": a change that only adds a check).

At enqueue a brief whose patch touches a non-test file under a `dry_required_runs_when` run's `paths` shows that run
passing in its DRY RUN block, read exactly as DRYREQ reads `dry_required_runs`.
  AG-1  a patch touching src/lib with no agent-gate run ⇒ "DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN" naming the file and run
  AG-2  "agent-write-gate-1.test.ts … → exit 0" ⇒ []; a failing run rescued by a later leg's rc 0 ⇒ still refused
  AG-3  a patch touching only a component, or only a test under src/lib ⇒ not required
  AG-4  no patch named ⇒ not judged; PREFIRE_AGENT_GATE_RUN=off / PREFIRE_DRY_REQUIRED=off ⇒ []; no key ⇒ []
  AG-5  a malformed key fails closed
  AG-6  check() runs it only with enqueue=True
  AG-7  the shipped config: clinical-mp requires agent-write-gate-1 for src/lib, src/daemon, server; the base
        dry_required_runs entry is unchanged; orchestrator has no key
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

RUN = {"name": "agent-gate tests (agent-write-gate-1)", "pattern": r"agent-write-gate-1\b",
       "paths": ["src/lib/**", "src/daemon/**", "server/**"]}


def patch(*paths: str) -> str:
    return "".join("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,1 +1,1 @@\n-a\n+b\n" % (p, p, p, p) for p in paths)


@pytest.fixture
def ag(tmp_path, monkeypatch):
    cfg = tmp_path / "repos.yaml"

    def config(runs=RUN):
        entry = {"project_dir": str(tmp_path), "merge_target": "main"}
        if runs is not None:
            entry["dry_required_runs_when"] = [runs] if isinstance(runs, dict) else runs
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry, "bare": {"project_dir": str(tmp_path)}}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_DRY_REQUIRED", raising=False)
    monkeypatch.delenv("PREFIRE_AGENT_GATE_RUN", raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text, dry: str = "- nothing", repo: str = "clinical-mp") -> Path:
        n[0] += 1
        ref = "(no patch)"
        if text is not None:
            (tmp_path / "_eos" / f"p{n[0]}.patch").write_text(text)
            ref = f"`~/_eos/p{n[0]}.patch`"
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo={repo}\n\n# T\n\n## G-LINES\n- apply {ref}\n\n"
                     f"## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config


def test_ag1_shared_writer_without_the_run_refuses(ag):
    brief, _ = ag
    problems = prefire.dry_required_when_problems(brief(patch("src/lib/tasks/task-crud.ts")))
    assert len(problems) == 1 and "DRYWHEN ❌ PREFIRE-AGENT-GATE-RUN" in problems[0]
    assert "src/lib/tasks/task-crud.ts" in problems[0] and "agent-write-gate-1" in problems[0]


def test_ag2_passing_run(ag):
    brief, _ = ag
    ok = "- `npx --no-install vitest run src/daemon/__tests__/agent-write-gate-1.test.ts` → exit 0 (52 passed)"
    assert prefire.dry_required_when_problems(brief(patch("src/lib/tasks/task-crud.ts"), ok)) == []
    bad = "- `vitest run src/daemon/__tests__/agent-write-gate-1.test.ts` → exit 1 · tsc → exit 0"
    assert len(prefire.dry_required_when_problems(brief(patch("server/x.ts"), bad))) == 1


def test_ag3_paths_not_reached(ag):
    brief, _ = ag
    assert prefire.dry_required_when_problems(brief(patch("src/components/x/Card.tsx"))) == []
    assert prefire.dry_required_when_problems(brief(patch("src/lib/tasks/__tests__/task-crud.test.ts"))) == []


def test_ag4_not_judged(ag, monkeypatch):
    brief, _ = ag
    assert prefire.dry_required_when_problems(brief(None)) == []
    assert prefire.dry_required_when_problems(brief(patch("src/lib/a.ts"), repo="bare")) == []
    monkeypatch.setenv("PREFIRE_AGENT_GATE_RUN", "off")
    assert prefire.dry_required_when_problems(brief(patch("src/lib/a.ts"))) == []
    monkeypatch.delenv("PREFIRE_AGENT_GATE_RUN")
    monkeypatch.setenv("PREFIRE_DRY_REQUIRED", "off")
    assert prefire.dry_required_when_problems(brief(patch("src/lib/a.ts"))) == []


def test_ag5_malformed_fails_closed(ag):
    brief, config = ag
    config(runs=[{"name": "x", "pattern": "y"}])
    assert "fails closed" in prefire.dry_required_when_problems(brief(patch("src/lib/a.ts")))[0]
    config(runs={"name": "x", "pattern": "(", "paths": ["src/lib/**"]})
    assert "does not compile" in prefire.dry_required_when_problems(brief(patch("src/lib/a.ts")))[0]


def test_ag6_check_runs_it_only_at_enqueue(ag, monkeypatch):
    brief, _ = ag
    b = brief(patch("src/lib/a.ts"))
    monkeypatch.setattr(prefire, "dry_required_when_problems", lambda f: ["DRYWHEN ❌ sentinel"])
    assert "DRYWHEN ❌ sentinel" not in prefire.check(b)
    assert "DRYWHEN ❌ sentinel" in prefire.check(b, enqueue=True)


def test_ag7_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["clinical-mp"]["dry_required_runs_when"] == [RUN]
    assert shipped["clinical-mp"]["dry_required_runs"] == [
        {"name": "tsc -p server", "pattern": r"tsc\b[^\n]*?-p\s+server\b|npm run typecheck\b"}]
    assert "dry_required_runs_when" not in shipped["orchestrator"]
