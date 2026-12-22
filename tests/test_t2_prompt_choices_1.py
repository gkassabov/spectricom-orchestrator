"""[T2-PROMPT-CHOICES-1] Kanban 1505 (backlog 1493) — retro 12-04→12-11 §13, E-4 as code, #24, L-770; RA-3.

12-10 J5 BLOCKED: the T2 prompt said Confirm; the AI lines also needed Remove / Dismiss, which the T1 driver presses.
scripts/t2_prompt_check.py (T2-PROMPT-BUILD-CHECK-1, Kanban 1413) now also checks the prompt's choices against the
T1 driver's own (scripts/pilot_t1.py + pilot_t1_driver.mjs, read, never run).
  C-1  the driver's choices are read from its source: the AI-line loop, the Sign press, the Longevity box
  C-2  a choice the driver never makes ⇒ exit 1; of "or" alternatives one is enough
  C-3  one AI-line choice without the other two ⇒ exit 1 (L-770); all three ⇒ clean
  C-4  a prompt that signs without the Longevity question's answer ("Enrol") ⇒ exit 1
  C-5  `driver-waiver: "<choice>" — <why>` declares a choice beyond T1 (listed, not failed); no reason ⇒ refused
  C-6  main: the driver unreadable ⇒ exit 2 (fails closed); T2_PROMPT_CHOICES=off ⇒ not judged, said
  C-7  check() without a driver judges no choices (1413's callers unchanged)
A temp git repo stands in for clinical-mp. No network, no store.
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import t2_prompt_check as t2  # noqa: E402

LABELS = ["Start visit", "Begin visit", "Confirm", "Remove", "Dismiss", "Enrol", "Sign and submit", "Sign the note"]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def src(tmp_path):
    repo = tmp_path / "cmp"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "ui.tsx").write_text("".join("<button>%s</button>\n" % l for l in LABELS))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    return t2.Source(repo, git(repo, "rev-parse", "HEAD"))


@pytest.fixture(scope="module")
def driver():
    d, why = t2.driver_choices(t2.DRIVER_PY, t2.DRIVER_MJS)
    assert d is not None, why
    return d


def prompt(body: str, extra: str = "") -> str:
    labels = [l for l in LABELS if '"%s"' % l in body]
    bc = "".join('- label: "%s"\n' % l for l in labels) + extra
    return "# T2\n\n## BUILD CHECK\n%s\n=====\n%s\n=====\n" % (bc, body)


def run(src, driver, body, extra=""):
    return t2.check(prompt(body, extra), src, None, driver)


class TestC1Driver:
    def test_the_driver_is_read_from_its_source(self, driver):
        assert driver.review == ["Confirm", "Remove", "Dismiss"]
        assert driver.sign == "Sign and submit →" and driver.longevity == ["Enrol"]
        for c in ("start visit", "longevity initial consultation", "review and finalize", "keep", "discontinue"):
            assert c in driver.choices, c


class TestC2Reach:
    def test_choices_the_driver_makes_are_clean(self, src, driver):
        code, lines = run(src, driver, 'Press "Start visit". Then click "Confirm", then "Remove", then "Dismiss".')
        assert code == 0, "\n".join(lines)
        assert any(l.startswith("✅ choices — 4 named") for l in lines)

    def test_a_choice_the_driver_never_makes_is_exit_1(self, src, driver):
        code, lines = run(src, driver, 'Press "Start visit". Then press "Sign the note".')
        assert code == 1
        assert any(l.startswith('❌ choice "Sign the note" — the T1 driver never makes it') for l in lines)

    def test_of_alternatives_one_is_enough(self, src, driver):
        code, lines = run(src, driver, 'Press "Begin visit" or "Start visit".')
        assert code == 0, "\n".join(lines)


class TestC3AiLines:
    def test_confirm_alone_is_the_j5_block(self, src, driver):
        code, lines = run(src, driver, 'On each AI line press "Confirm".')
        assert code == 1
        assert any('names the AI-line review but not "Remove", "Dismiss"' in l for l in lines), "\n".join(lines)


class TestC4Sign:
    def test_signing_without_the_longevity_answer_is_exit_1(self, src, driver):
        code, lines = run(src, driver, 'Press "Sign and submit".')
        assert code == 1 and any('never answers the Longevity question ("Enrol")' in l for l in lines)

    def test_signing_with_it_is_clean(self, src, driver):
        code, lines = run(src, driver, 'Answer the Longevity question: tick "Enrol". Then press "Sign and submit".')
        assert code == 0, "\n".join(lines)


class TestC5Waiver:
    def test_a_declared_waiver_is_listed_not_failed(self, src, driver):
        code, lines = run(src, driver, 'Press "Sign the note".',
                          '- driver-waiver: "Sign the note" — J6 walks the new note screen T1 has not reached\n')
        assert code == 0, "\n".join(lines)
        assert any(l.startswith("· driver-waiver Sign the note — declared beyond the T1 driver") for l in lines)

    def test_a_waiver_without_a_reason_is_refused(self, src, driver):
        code, lines = run(src, driver, 'Press "Sign the note".', '- driver-waiver: "Sign the note"\n')
        assert code == 1 and any("driver-waiver line gives no reason" in l for l in lines)


class TestC6Main:
    def test_an_unreadable_driver_is_not_judged(self, src, tmp_path, monkeypatch, capsys):
        p = tmp_path / "p.md"
        p.write_text(prompt('Press "Start visit".'))
        monkeypatch.delenv("T2_PROMPT_CHOICES", raising=False)
        monkeypatch.setattr(t2, "DRIVER_PY", tmp_path / "missing.py")
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref, "--no-store"]) == 2
        assert "the T1 driver cannot be read" in capsys.readouterr().out

    def test_off_is_said_and_not_judged(self, src, tmp_path, monkeypatch, capsys):
        p = tmp_path / "p.md"
        p.write_text(prompt('Press "Sign the note".'))
        monkeypatch.setenv("T2_PROMPT_CHOICES", "off")
        monkeypatch.setenv("T2_PROMPT_WALK", "off")          # TP1-G1: this test judges the older rules only
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref, "--no-store"]) == 0
        assert "choices not judged (T2_PROMPT_CHOICES=off)" in capsys.readouterr().out

    def test_main_judges_the_choices(self, src, tmp_path, monkeypatch, capsys):
        p = tmp_path / "p.md"
        p.write_text(prompt('Press "Sign the note".'))
        monkeypatch.delenv("T2_PROMPT_CHOICES", raising=False)
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref, "--no-store"]) == 1
        assert "the T1 driver never makes it" in capsys.readouterr().out


class TestC7NoDriver:
    def test_check_without_a_driver_judges_no_choices(self, src):
        code, lines = t2.check(prompt('Press "Sign the note".'), src, None)
        assert code == 0 and not any("choice" in l for l in lines)
