"""[QUEUE-STEM-CLASS-1] dream DR-2026-12-14-3 (L-765 broken again: 12-13 `0000hb24-…` sorted before `000vm1-…`, which
waited 17:0x → 19:32); RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8": a change that only adds a check).

config/repos.yaml `stem_classes` maps each class of brief to its stem's zero prefix; prefire --enqueue refuses a stem
whose zeros fit no class of its repo, or not its declared class, and prints the correct stem.
  QSC-1  the shipped table: SAFETY 7, L / HRT 6, Dr K fix 6, ORCH 5, clinical 2 (default), Yorsie 2 (default)
  QSC-2  ORCH: 00000… passes; 0000… (dr1 / dr2 / gw1) is refused with the 00000… stem printed
  QSC-3  clinical: 00… passes; 0000hb24 and 000vm1 are refused with 00… printed and the 6-zero alternative named
  QSC-4  a 6-zero clinical stem with no class= passes with one ⚠ note; class=L / class=DRK pass; class=CLINICAL on it,
         or an unknown class=, is refused
  QSC-5  tier= names the class: tier=SAFETY on 7 zeros passes; tier=L on 00… is refused with 000000… printed
  QSC-6  a repo with no class is not judged; PREFIRE_STEM_CLASS=off skips; a malformed table fails closed
  QSC-7  stem_class_judge reads the brief's file name and header; --stems census is read-only, one line per brief
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

SHIPPED = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["stem_classes"]
CLASSES, ERR = prefire.stem_class_table(SHIPPED)


def v(name, **header):
    return prefire.stem_class_verdict(name, header, CLASSES)


def test_qsc1_shipped_table():
    assert ERR is None
    want = {"SAFETY": ["0000000"], "L": ["000000"], "DRK": ["000000"], "ORCH": ["00000"], "CLINICAL": ["00"],
            "YORSIE": ["00"]}
    assert {n: c["zeros"] for n, c in CLASSES.items()} == want
    assert [n for n, c in CLASSES.items() if c["default"]] == ["ORCH", "CLINICAL", "YORSIE"]
    assert CLASSES["L"]["tiers"] == ["L", "HRT"] and CLASSES["SAFETY"]["tiers"] == ["SAFETY"]


def test_qsc2_orch():
    assert v("00000qw1-orch-queue-wait-bundle-1.md", repo="orchestrator")[0] == "ok"
    verdict, line = v("0000dr1-orch-dream-1213-bundle-1.md", repo="orchestrator")
    assert verdict == "refuse" and "STEMCLASS ❌ QUEUE-STEM-CLASS" in line
    assert "Correct stem: 00000dr1-orch-dream-1213-bundle-1.md (ORCH)" in line, line
    assert v("00000001283-literal-expansion-cap-1.md", repo="orchestrator", tier="SAFETY")[0] == "ok"


def test_qsc3_clinical():
    assert v("00hb25-harness-flakes-bundle-25.md", repo="clinical-mp")[0] == "ok"
    verdict, line = v("0000hb24-harness-flakes-bundle-24.md", repo="clinical-mp")
    assert verdict == "refuse" and "has 4 leading zero(s)" in line
    assert "Correct stem: 00hb24-harness-flakes-bundle-24.md (clinical)" in line, line
    assert "000000hb24-harness-flakes-bundle-24.md for L / HRT (class=L)" in line, line
    verdict, line = v("000vm1-mobile-thread-truth-bundle-1.md", repo="clinical-mp")
    assert verdict == "refuse" and "Correct stem: 00vm1-mobile-thread-truth-bundle-1.md" in line


def test_qsc4_six_zero_clinical():
    verdict, line = v("000000hb23-harness-flakes-bundle-23.md", repo="clinical-mp")
    assert verdict == "note" and line.startswith("STEMCLASS ⚠") and "class=L or class=DRK" in line, line
    assert "00hb23-harness-flakes-bundle-23.md (clinical)" in line
    assert v("000000k6-drk-bundle-1.md", repo="clinical-mp", **{"class": "DRK"})[0] == "ok"
    assert v("000000lv1-visit-display-truth-bundle-1.md", repo="clinical-mp", **{"class": "l"})[0] == "ok"
    verdict, line = v("000000hb23-x.md", repo="clinical-mp", **{"class": "CLINICAL"})
    assert verdict == "refuse" and "Correct stem: 00hb23-x.md" in line, line
    verdict, line = v("00x.md", repo="clinical-mp", **{"class": "BOGUS"})
    assert verdict == "refuse" and "is not a stem class of repo clinical-mp" in line


def test_qsc5_tier_names_the_class():
    assert v("0000000sf1-x.md", repo="clinical-mp", tier="SAFETY")[0] == "ok"
    verdict, line = v("00k9-x.md", repo="clinical-mp", tier="L")
    assert verdict == "refuse" and "Correct stem: 000000k9-x.md" in line and "(tier=L)" in line, line


def test_qsc6_skip_off_malformed(tmp_path, monkeypatch):
    assert v("108-minig-listen-1.md", repo="ai-foundation")[0] == "skip"
    b = tmp_path / "0000hb24-x.md"
    b.write_text("#!queue model=m effort=high repo=clinical-mp\n\n# T\n")
    monkeypatch.setattr(prefire, "REPOS_CONFIG", ROOT / "config" / "repos.yaml")
    monkeypatch.delenv("PREFIRE_STEM_CLASS", raising=False)
    problems, said = prefire.stem_class_judge(b)
    assert len(problems) == 1 and "Correct stem: 00hb24-x.md" in problems[0] and said is None
    monkeypatch.setenv("PREFIRE_STEM_CLASS", "off")
    assert prefire.stem_class_judge(b) == ([], None)
    monkeypatch.delenv("PREFIRE_STEM_CLASS")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {}, "stem_classes": {"ORCH": {"zeros": "0x0", "repos": ["orchestrator"]}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    problems, _ = prefire.stem_class_judge(b)
    assert len(problems) == 1 and "fails closed" in problems[0]
    cfg.write_text(yaml.safe_dump({"repos": {}}))
    assert prefire.stem_class_judge(b) == ([], "— not judged: repos.yaml has no stem_classes")


def test_qsc7_judge_and_census(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "REPOS_CONFIG", ROOT / "config" / "repos.yaml")
    monkeypatch.delenv("PREFIRE_STEM_CLASS", raising=False)
    d = tmp_path / "done"
    d.mkdir()
    for name, repo in (("00000a1-x.md", "orchestrator"), ("0000b1-x.md", "clinical-mp"), ("000000c1-x.md", "clinical-mp"),
                       ("00yf2-x.md", "yorsie")):
        (d / name).write_text("#!queue model=m effort=high repo=%s\n" % repo)
    before = sorted(p.name for p in d.iterdir())
    lines = prefire.stem_census([d])
    assert [l.split()[0] for l in lines] == ["note", "ok", "refuse", "ok"], lines
    assert sorted(p.name for p in d.iterdir()) == before
    ok = tmp_path / "00000a1-x.md"
    ok.write_text("#!queue model=m effort=high repo=orchestrator\n")
    problems, said = prefire.stem_class_judge(ok)
    assert problems == [] and said.startswith("✅ QUEUE-STEM-CLASS — 00000a1-x.md is ORCH")
