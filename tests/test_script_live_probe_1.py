# filename: tests/test_script_live_probe_1.py
"""SCRIPT-LIVE-PROBE-1 — a T1 / journey / owner script route shows one live run on its target before READY.

LESSONS L-746 (George 2026-12-09 19:18 ET "Yes to P1–P5"): 1280's T1 steps 6–9 had never run as a script before they
gated the pilot's rollback → 7 rollbacks in 9 h 35 m and five fix routes. A brief whose ALLOWED FILES name a path its
repo's `live_probe_paths` (config/repos.yaml) names carries a '## LIVE RUN (pasted)' block outside a code fence, with a
`Target:` line and at least one run-result line; prefire refuses it otherwise (LIVE ❌), at the fire and at enqueue.

  LP-1  a live-probe path and no LIVE RUN block → one LIVE refusal naming the path
  LP-2  a block with a Target and a result → no refusal; the pass detail names the target
  LP-3  no Target line / no result line → one refusal each
  LP-4  a block inside a code fence is not read
  LP-5  not judged: only test files, a path no glob names, a repo with no live_probe_paths
  LP-6  switches: PREFIRE_LIVE=off; DRY's PREFIRE_DRYRUN=off; enqueue_problems carries LIVE beside DRY
  LP-7  check() carries the LIVE refusal; the real config names the orchestrator's T1 / refresh / owner-flow scripts
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

DRY = "## DRY RUN (pasted)\n- P-1 `pytest -q tests/test_x.py` → 3 passed\n"
LIVE_OK = ("## LIVE RUN (pasted)\n- Target: the pilot :3006 at feb68341 (synthetic twin)\n"
           "- `python3 scripts/pilot_t1.py run` → exit 0, T1 PASS 10/10 steps\n")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = tmp_path / "repos.yaml"
    c.write_text(yaml.safe_dump({"prefire_dryrun": "required", "repos": {
        "orch": {"project_dir": str(tmp_path), "live_probe_paths": ["scripts/pilot_t1.py", "scripts/pilot_*.mjs"]},
        "plain": {"project_dir": str(tmp_path)}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", c)
    monkeypatch.delenv(prefire.LIVE_ENV, raising=False)
    monkeypatch.delenv(prefire.DRYRUN_ENV, raising=False)
    return c


def brief(tmp_path, allowed=("scripts/pilot_t1.py",), body=DRY, repo="orch", name="00000x-live-1.md"):
    files = "".join(f"- `{p}`\n" for p in allowed)
    p = tmp_path / name
    p.write_text(f"#!queue model=m effort=e repo={repo}\n\n# X\n## Kanban: SCP_Kanban row 1\n\n## ALLOWED FILES\n"
                 f"{files}\n{body}\n## HANDBACK\nx\n", encoding="utf-8")
    return p


def live(fails):
    return [f for f in fails if f.startswith("LIVE")]


class TestLP1Missing:
    def test_a_live_probe_path_without_a_live_run_block_is_refused(self, cfg, tmp_path):
        out = prefire.live_run_problems(brief(tmp_path))
        assert len(out) == 1 and out[0].startswith("LIVE ❌ LIVE RUN — the brief changes scripts/pilot_t1.py"), out
        assert "'## LIVE RUN (pasted)'" in out[0] and "L-746" in out[0]

    def test_a_glob_names_the_driver_too(self, cfg, tmp_path):
        out = prefire.live_run_problems(brief(tmp_path, allowed=("scripts/pilot_t1_driver.mjs",)))
        assert len(out) == 1 and "scripts/pilot_t1_driver.mjs" in out[0]


class TestLP2Pass:
    def test_target_and_result_pass_and_the_summary_names_the_target(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n" + LIVE_OK)
        assert prefire.live_run_problems(b) == []
        s = prefire.live_run_summary(b)
        assert s and "target the pilot :3006 at feb68341" in s and "scripts/pilot_t1.py" in s, s


class TestLP3Faults:
    def test_no_target_line(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n## LIVE RUN (pasted)\n- `python3 scripts/pilot_t1.py run` → exit 0\n")
        (f,) = prefire.live_run_problems(b)
        assert "no `Target:` line" in f

    def test_no_result_line(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n## LIVE RUN (pasted)\n- Target: the pilot\n- it looked fine\n")
        (f,) = prefire.live_run_problems(b)
        assert "holds no run result" in f


class TestLP4Fence:
    def test_a_fenced_block_is_not_read(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n```\n" + LIVE_OK + "```\n")
        out = prefire.live_run_problems(b)
        assert len(out) == 1 and "the brief changes" in out[0]


class TestLP5NotJudged:
    @pytest.mark.parametrize("allowed, repo", [(("tests/test_pilot_t1_x.py",), "orch"), (("scripts/other.py",), "orch"),
                                               (("scripts/pilot_t1.py",), "plain")])
    def test_not_a_live_probe_route(self, cfg, tmp_path, allowed, repo):
        b = brief(tmp_path, allowed=allowed, repo=repo)
        assert prefire.live_run_problems(b) == [] and prefire.live_run_summary(b) is None


class TestLP6Switches:
    def test_prefire_live_off(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setenv(prefire.LIVE_ENV, "off")
        assert prefire.live_run_problems(brief(tmp_path)) == []

    def test_enqueue_problems_carries_live_beside_dry(self, cfg, tmp_path):
        assert live(prefire.enqueue_problems(brief(tmp_path), cfg)), prefire.enqueue_problems(brief(tmp_path), cfg)
        assert not live(prefire.enqueue_problems(brief(tmp_path, body=DRY + "\n" + LIVE_OK), cfg))

    def test_dry_off_skips_live_at_enqueue(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setenv(prefire.DRYRUN_ENV, "off")
        assert not live(prefire.enqueue_problems(brief(tmp_path), cfg))


class TestLP7Wiring:
    def test_check_carries_the_live_refusal(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setattr(prefire, "check_kanban", lambda p: (None, "SCP_Kanban row 1 READY (t)"))
        assert live(prefire.check(brief(tmp_path)))
        assert not live(prefire.check(brief(tmp_path, body=DRY + "\n" + LIVE_OK)))

    def test_the_real_config_names_the_orchestrator_live_scripts(self):
        repos = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))["repos"]
        assert repos["orchestrator"][prefire.LIVE_PATHS_KEY] == [
            "scripts/pilot_t1.py", "scripts/pilot_t1_driver.mjs", "scripts/pilot_t1_notes.txt",
            "scripts/pilot_refresh.py", "scripts/owner_flow.sh"]
