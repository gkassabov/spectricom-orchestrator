# filename: tests/test_lane_claim_verify_1.py
"""LANE-CLAIM-VERIFY-1 (Kanban 1428) — a metric route pastes the prior hand count; an agrees / matches claim pastes
both numbers (prefire CLAIM, beside DRY and LIVE).

Retro S7-CORE-78 fix 6, LESSONS L-764 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1): 1379's handback said "hand
count agrees" — script CFR 0/34 against the hand 2/31; merged 0ae961f before anyone compared; fix 1381.
  CV-1  a metric path and no HAND COUNT block → one CLAIM refusal naming the path
  CV-2  a Source line and a hand line with both numbers → no refusal; the summary names the source
  CV-3  no Source line / no hand line with two numbers → one refusal each
  CV-4  the 1379 words "hand count agrees" in the DRY RUN → refused; the same line with both numbers passes
  CV-5  not judged: only test files, a path no glob names, a repo with no metric_paths (claim words there too)
  CV-6  switches: PREFIRE_CLAIM=off; DRY's PREFIRE_DRYRUN=off; enqueue_problems carries CLAIM beside DRY
  CV-7  check() carries the refusal; the real config names scripts/opx5.py; a fenced block is not read
  CV-8  numbers_on reads counts, ratios, times and percentages, never a sha or a word with digits
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

DRY = "## DRY RUN (pasted)\n- P-1 `pytest -q tests/test_opx5_x.py` → 3 passed\n"
HAND_OK = ("## HAND COUNT (pasted)\n- Source: Spectricom_S7-CORE-77_Retrospective.md §OPX-5 (hand count)\n"
           "- CFR script 2/31 · hand 2/31; median lead time script 4:19:00 · hand 4:19:00\n")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = tmp_path / "repos.yaml"
    c.write_text(yaml.safe_dump({"prefire_dryrun": "required", "repos": {
        "orch": {"project_dir": str(tmp_path), "metric_paths": ["scripts/opx5.py", "scripts/opx_*.py"]},
        "plain": {"project_dir": str(tmp_path)}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", c)
    monkeypatch.delenv(prefire.CLAIM_ENV, raising=False)
    monkeypatch.delenv(prefire.DRYRUN_ENV, raising=False)
    return c


def brief(tmp_path, allowed=("scripts/opx5.py",), body=DRY, repo="orch", name="00000x-claim-1.md"):
    files = "".join(f"- `{p}`\n" for p in allowed)
    p = tmp_path / name
    p.write_text(f"#!queue model=m effort=e repo={repo}\n\n# X\n## Kanban: SCP_Kanban row 1\n\n## ALLOWED FILES\n"
                 f"{files}\n{body}\n## HANDBACK\nx\n", encoding="utf-8")
    return p


def claim(fails):
    return [f for f in fails if f.startswith("CLAIM")]


class TestCV1Missing:
    def test_a_metric_path_without_a_hand_count_block_is_refused(self, cfg, tmp_path):
        out = prefire.claim_problems(brief(tmp_path))
        assert len(out) == 1 and out[0].startswith("CLAIM ❌ HAND COUNT — the brief changes scripts/opx5.py"), out
        assert "'## HAND COUNT (pasted)'" in out[0] and "L-764" in out[0]

    def test_a_glob_names_another_metric_script(self, cfg, tmp_path):
        out = prefire.claim_problems(brief(tmp_path, allowed=("scripts/opx_gameday.py",)))
        assert len(out) == 1 and "scripts/opx_gameday.py" in out[0]


class TestCV2Pass:
    def test_source_and_hand_numbers_pass(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n" + HAND_OK)
        assert prefire.claim_problems(b) == []
        s = prefire.claim_summary(b)
        assert s and "source Spectricom_S7-CORE-77_Retrospective.md" in s and "scripts/opx5.py" in s, s


class TestCV3Faults:
    def test_no_source_line(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n## HAND COUNT (pasted)\n- CFR script 2/31 · hand 2/31\n")
        (f,) = prefire.claim_problems(b)
        assert "no `Source:` line" in f

    def test_no_hand_line_with_two_numbers(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n## HAND COUNT (pasted)\n- Source: the S7-CORE-77 retro\n- hand count 2/31\n")
        (f,) = prefire.claim_problems(b)
        assert "no line names the hand count with two numbers" in f


class TestCV4AgreeClaim:
    def test_the_1379_words_are_refused(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "- script vs hand count agrees\n\n" + HAND_OK)
        (f,) = prefire.claim_problems(b)
        assert f.startswith("CLAIM ❌ line ") and "'agrees' without both numbers" in f

    def test_the_same_claim_with_both_numbers_passes(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "- CFR script 2/31 agrees with hand 2/31\n\n" + HAND_OK)
        assert prefire.claim_problems(b) == []

    def test_a_claim_in_the_hand_block_needs_both_numbers_too(self, cfg, tmp_path):
        b = brief(tmp_path, body=DRY + "\n" + HAND_OK + "- the median matches\n")
        (f,) = prefire.claim_problems(b)
        assert "'matches' without both numbers" in f


class TestCV5NotJudged:
    @pytest.mark.parametrize("allowed, repo", [(("tests/test_opx5_x.py",), "orch"), (("scripts/other.py",), "orch"),
                                               (("scripts/opx5.py",), "plain")])
    def test_not_a_metric_route(self, cfg, tmp_path, allowed, repo):
        b = brief(tmp_path, allowed=allowed, repo=repo, body=DRY + "- the hand count agrees\n")
        assert prefire.claim_problems(b) == [] and prefire.claim_summary(b) is None


class TestCV6Switches:
    def test_prefire_claim_off(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setenv(prefire.CLAIM_ENV, "off")
        assert prefire.claim_problems(brief(tmp_path)) == []

    def test_enqueue_problems_carries_claim_beside_dry(self, cfg, tmp_path):
        assert claim(prefire.enqueue_problems(brief(tmp_path), cfg))
        assert not claim(prefire.enqueue_problems(brief(tmp_path, body=DRY + "\n" + HAND_OK), cfg))

    def test_dry_off_skips_claim_at_enqueue(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setenv(prefire.DRYRUN_ENV, "off")
        assert not claim(prefire.enqueue_problems(brief(tmp_path), cfg))


class TestCV7Wiring:
    def test_check_carries_the_claim_refusal(self, cfg, tmp_path, monkeypatch):
        monkeypatch.setattr(prefire, "check_kanban", lambda p: (None, "SCP_Kanban row 1 READY (t)"))
        assert claim(prefire.check(brief(tmp_path)))
        assert not claim(prefire.check(brief(tmp_path, body=DRY + "\n" + HAND_OK)))

    def test_a_fenced_block_is_not_read(self, cfg, tmp_path):
        out = prefire.claim_problems(brief(tmp_path, body=DRY + "\n```\n" + HAND_OK + "```\n"))
        assert len(out) == 1 and "the brief changes" in out[0]

    def test_the_real_config_names_opx5(self):
        repos = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))["repos"]
        assert repos["orchestrator"][prefire.CLAIM_PATHS_KEY] == ["scripts/opx5.py"]


class TestCV8Numbers:
    @pytest.mark.parametrize("line, want", [
        ("CFR 0/34 vs hand 2/31", ["0/34", "2/31"]),
        ("median 4:19:00 · hand 4:19:00", ["4:19:00", "4:19:00"]),
        ("main 0e28cb3 and sha eb97b70", []),
        ("S7-CORE-77 and L-764", []),
        ("157 passed, 12.5% slower", ["157", "12.5%"]),
    ])
    def test_numbers_on(self, line, want):
        assert prefire.numbers_on(line) == want
