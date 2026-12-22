"""[T2-PROMPT-BUILD-STAMP-1] dream DR-2026-12-13-4; George 2026-12-13 06:34 ET "Aligned on all DRs"; L-683.
  BS-1  stamp = the served sha, step 0 present, no tab instruction ⇒ READY
  BS-2  the app serves another sha ⇒ NOT READY, "stale build"
  BS-3  no `- build:` entry, or a malformed one ⇒ NOT READY
  BS-4  no step-0 line (build-info.json + the sha) ⇒ NOT READY
  BS-5  "open a new tab" / "close the tab" / "reload the tab" ⇒ NOT READY, each named
  BS-6  stamp None ⇒ not judged (callers unchanged); served unreadable ⇒ NOT JUDGED (2)
  BS-7  main: no --ref ⇒ judged against the served sha; --ref ⇒ "not judged", said; T2_PROMPT_STAMP=off ⇒ said
"""
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import t2_prompt_check as t2  # noqa: E402

SHA = "abc1234def5678abc1234def5678abc1234def56"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def src(tmp_path):
    repo = tmp_path / "cmp"
    (repo / "src").mkdir(parents=True)
    (repo / "src/Home.tsx").write_text("<button>Start visit</button>\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    return t2.Source(repo, git(repo, "rev-parse", "HEAD"))


def prompt(stamp="- build: abc1234", step0=True, extra=""):
    s0 = "0. In this tab, type http://localhost:3004/build-info.json — the sha must start abc1234; else stop.\n" \
        if step0 else ""
    return ("# T2\n\n## BUILD CHECK\n- label: \"Start visit\"\n%s\n\n=====\n%s1. Press \"Start visit\".\n%s=====\n"
            % (stamp, s0, extra))


def test_bs1_ready(src):
    code, lines = t2.check(prompt(), src, None, None, {"served": SHA})
    assert code == t2.EXIT_READY, lines
    assert any("✅ build stamp abc1234" in l for l in lines)


def test_bs2_stale(src):
    code, lines = t2.check(prompt(), src, None, None, {"served": "fff0000aaaa"})
    assert code == t2.EXIT_NOT_READY and any("stale build" in l for l in lines), lines


def test_bs3_missing_or_malformed(src):
    for stamp in ("", "- build: nothex", "- build: abc1234\n- build: abc1235"):
        code, lines = t2.check(prompt(stamp=stamp), src, None, None, {"served": SHA})
        assert code == t2.EXIT_NOT_READY and any("build stamp —" in l for l in lines), (stamp, lines)


def test_bs4_no_step0(src):
    code, lines = t2.check(prompt(step0=False), src, None, None, {"served": SHA})
    assert code == t2.EXIT_NOT_READY and any("no step 0" in l for l in lines), lines


def test_bs5_tab_instructions(src):
    for words in ("Open a new tab first.", "Then close the tab.", "Reload the tab.", "Press ctrl+T."):
        code, lines = t2.check(prompt(extra=words + "\n"), src, None, None, {"served": SHA})
        assert code == t2.EXIT_NOT_READY and any("tab instruction" in l for l in lines), (words, lines)


def test_bs6_not_judged(src):
    code, lines = t2.check(prompt(stamp="", step0=False), src, None)
    assert code == t2.EXIT_READY, lines
    code, lines = t2.check(prompt(), src, None, None, {"served": None})
    assert code == t2.EXIT_NOT_JUDGED, lines


def test_bs7_main(src, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("T2_PROMPT_CHOICES", "off")
    monkeypatch.setenv("T2_PROMPT_WALK", "off")          # TP1-G1: this test judges the older rules only
    monkeypatch.delenv("T2_PROMPT_STAMP", raising=False)
    first = src.ref
    (src.path / "src/Other.tsx").write_text("x\n")
    git(src.path, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(src.path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "second")
    second = git(src.path, "rev-parse", "HEAD")
    p = tmp_path / "p.md"
    p.write_text(prompt(stamp="- build: %s" % first[:7]).replace("abc1234", first[:7]))

    def opener(sha):
        return lambda url, timeout=10: io.BytesIO(json.dumps({"sha": sha}).encode())

    assert t2.main([str(p), "--source", str(src.path), "--no-store"], opener=opener(first)) == 0
    assert t2.main([str(p), "--source", str(src.path), "--no-store"], opener=opener(second)) == 1
    capsys.readouterr()
    assert t2.main([str(p), "--source", str(src.path), "--ref", second, "--no-store"]) == 0
    assert "build stamp not judged (--ref given" in capsys.readouterr().out
    monkeypatch.setenv("T2_PROMPT_STAMP", "off")
    assert t2.main([str(p), "--source", str(src.path), "--no-store"], opener=opener(second)) == 0
    assert "T2_PROMPT_STAMP=off" in capsys.readouterr().out
