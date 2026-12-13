"""[PREFIRE-DRY-TSC-SERVER-1] dream DR-2026-12-13-1; George 2026-12-13 06:34 ET "Aligned on all DRs".

At enqueue a brief on a repo whose repos.yaml block has `dry_required_runs` shows each run passing in its DRY RUN block.
  DQ-1  "`tsc --noEmit -p server` → exit 0" passes; "npm run typecheck → exit 0" passes
  DQ-2  only the root tsc ⇒ "DRYREQ ❌ PREFIRE-DRY-TSC-SERVER" naming the run
  DQ-3  a failing server run whose line carries another leg's rc 0 after ' · ' ⇒ still refused
  DQ-4  a repo with no key ⇒ []; PREFIRE_DRY_REQUIRED=off ⇒ []
  DQ-5  a malformed key or a pattern that does not compile fails closed
  DQ-6  check() runs it only with enqueue=True
  DQ-7  the shipped config: clinical-mp requires `tsc -p server`; orchestrator requires nothing
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

RUN = {"name": "tsc -p server", "pattern": r"tsc\b[^\n]*?-p\s+server\b|npm run typecheck\b"}


@pytest.fixture
def dq(tmp_path, monkeypatch):
    cfg = tmp_path / "repos.yaml"

    def config(runs=RUN, repo="clinical-mp"):
        entry = {"project_dir": str(tmp_path), "merge_target": "main"}
        if runs is not None:
            entry["dry_required_runs"] = [runs] if isinstance(runs, dict) else runs
        cfg.write_text(yaml.safe_dump({"repos": {repo: entry, "bare": {"project_dir": str(tmp_path)}}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.delenv("PREFIRE_DRY_REQUIRED", raising=False)
    n = [0]

    def brief(dry: str, repo: str = "clinical-mp") -> Path:
        n[0] += 1
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo={repo}\n\n# T\n\n## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config


def test_dq1_passing_server_run(dq):
    brief, _ = dq
    line = "- `npx --no-install tsc --noEmit` (root) → exit 0 · `tsc --noEmit -p server` → exit 0 · eslint → rc 0"
    assert prefire.dry_required_problems(brief(line)) == []
    assert prefire.dry_required_problems(brief("- `npm run typecheck` → exit 0")) == []


def test_dq2_root_only_refuses(dq):
    brief, _ = dq
    problems = prefire.dry_required_problems(brief("- `npx --no-install tsc --noEmit` (root) → exit 0"))
    assert len(problems) == 1 and "DRYREQ ❌ PREFIRE-DRY-TSC-SERVER" in problems[0] and "`tsc -p server`" in problems[0]


def test_dq3_failing_server_run_is_not_rescued_by_a_later_leg(dq):
    brief, _ = dq
    problems = prefire.dry_required_problems(brief("- `tsc --noEmit -p server` → exit 2 · eslint → rc 0"))
    assert len(problems) == 1, problems


def test_dq4_not_judged(dq, monkeypatch):
    brief, config = dq
    assert prefire.dry_required_problems(brief("- nothing", repo="bare")) == []
    monkeypatch.setenv("PREFIRE_DRY_REQUIRED", "off")
    assert prefire.dry_required_problems(brief("- nothing")) == []


def test_dq5_malformed_fails_closed(dq):
    brief, config = dq
    config(runs=[{"name": "x"}])
    assert "fails closed" in prefire.dry_required_problems(brief("- nothing"))[0]
    config(runs={"name": "x", "pattern": "("})
    assert "does not compile" in prefire.dry_required_problems(brief("- nothing"))[0]


def test_dq6_check_runs_it_only_at_enqueue(dq, monkeypatch):
    brief, _ = dq
    b = brief("- nothing")
    monkeypatch.setattr(prefire, "dry_required_problems", lambda f: ["DRYREQ ❌ sentinel"])
    assert "DRYREQ ❌ sentinel" not in prefire.check(b)
    assert "DRYREQ ❌ sentinel" in prefire.check(b, enqueue=True)


def test_dq7_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["clinical-mp"]["dry_required_runs"] == [RUN]
    assert "dry_required_runs" not in shipped["orchestrator"]
