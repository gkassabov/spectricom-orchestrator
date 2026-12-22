"""[T2-PROMPT-VALUES-1] George 2026-12-22 13:12 ET (S7-CORE-93): "you've messed up the last multiple T prompts - why?
can't you improve and be less slopy?" — a tester prompt expected hs-CRP 3.28; the patient's own record reads 1.21.

  V-1  the :3004 prompt as it was sent is refused, naming 3.28 and what the record reads (1.21)
  V-2  with value lines that read the patient's record, the numbers are clean; a value line with another number is not
  V-3  a record of another patient, a record of another name, a missing record: refused
  V-4  what is no result (dates, times, ids, codes, the sha) asks for nothing; a count line covers its number
  V-5  two patients: a number in B's check is read from B, never from A
  V-6  main judges it; T2_PROMPT_VALUES=off says so
"""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t2_records import (BIRKELAND, BRENNAN, CALDER, DEV_BUILD, DEV_PROMPT, Records, judge, refusals, t2)  # noqa: E402

HSCRP = "Observation/2d1e8b8d-855b-4df6-b82f-a266872e6def"
APOB = "Observation/ee31e4dc-8d6d-48c0-b60f-3dca1f2a22a2"


@pytest.fixture
def dev():
    return Records("dev-records.json")


def with_lines(*lines, old="", new=""):
    text = DEV_PROMPT.read_text(encoding="utf-8")
    if old:
        assert old in text
        text = text.replace(old, new)
    return text.rstrip("\n") + "\n" + "\n".join(lines) + "\n"


def numbers(lines):
    return refusals(lines, "PASS line")


def test_v1_the_prompt_as_sent_is_refused_naming_3_28_and_the_record(dev):
    code, lines = judge(DEV_PROMPT, dev, DEV_BUILD)
    assert code == 1
    bad = refusals(lines, "number 3.28", "check A3")
    assert len(bad) == 1 and "reads hs-CRP 1.21 (%s valueQuantity.value)" % HSCRP in bad[0], bad
    assert len(numbers(lines)) == 2 and refusals(lines, "number 131", "reads ApoB 131")


def test_v2_numbers_read_from_the_record_are_clean(dev):
    text = with_lines("- value: ApoB 131 = %s valueQuantity.value" % APOB,
                      "- value: hs-CRP 1.21 = %s valueQuantity.value" % HSCRP, old="hs-CRP at 3.28", new="hs-CRP at 1.21")
    code, lines = judge(DEV_PROMPT, dev, DEV_BUILD, text)
    assert not numbers(lines) and any(ln.startswith("✅ numbers — 2 in the PASS lines") for ln in lines), lines
    assert any(ln.startswith("✅ value hs-CRP 1.21 = ") for ln in lines)


def test_v2b_a_value_line_with_the_wrong_number_is_refused(dev):
    text = with_lines("- value: hs-CRP 3.28 = %s valueQuantity.value" % HSCRP)
    code, lines = judge(DEV_PROMPT, dev, DEV_BUILD, text)
    assert code == 1 and refusals(lines, "value hs-CRP 3.28", "valueQuantity.value = 1.21", "the prompt says 3.28"), lines


@pytest.mark.parametrize("line,why", [
    ("- value: ApoB 131 = Observation/not-there valueQuantity.value", "not found"),
    ("- value: ApoB 131 = %s valueQuantity.value" % HSCRP, "is hs-CRP, not ApoB"),
    ("- value: ApoB = %s valueQuantity.value" % APOB, "value line is not"),
])
def test_v3_a_value_line_that_reads_something_else_is_refused(dev, line, why):
    _, lines = judge(DEV_PROMPT, dev, DEV_BUILD, with_lines(line))
    assert refusals(lines, "value ", why), lines


def test_v3b_a_record_of_another_patient_is_refused(dev):
    other = next(k for k, r in dev.data.items() if k.startswith("Observation/")
                 and r["subject"]["reference"] != BIRKELAND and "ApoB" in t2.record_names(r))
    n = dev.data[other]["valueQuantity"]["value"]
    _, lines = judge(DEV_PROMPT, dev, DEV_BUILD, with_lines("- value: ApoB %s = %s valueQuantity.value" % (n, other)))
    assert refusals(lines, "value ApoB", "not of the prompt's own patient"), lines


def test_v4_what_is_no_result_asks_for_nothing():
    text = ("PASS*: on 26 November and November 24, 2026-12-22 at 4:30 PM (or 2 PM) the sha 507b5bb, code E78.00, "
            "Encounter/05ea2bbd-e28a-4329-b0f6-11f11f432d98 at http://localhost:3004/x show TSH 2.4. FAIL: 9 of 9.")
    assert t2.pass_numbers(text) == [("2.4", "TSH")]
    assert t2.pass_numbers("For each check reply PASS*, FAIL, BLOCKED or NOT EXERCISED within 30 seconds.") == []


def test_v4b_a_count_line_covers_its_number():
    pid = "Patient/11111111-2222-3333-4444-555555555555"
    section = "- fact: %s\n- count: DiagnosticReport?subject=%s == 9\n" % (pid, pid)
    entries, _ = t2.parse_entries(section)
    assert t2.judge_numbers("A1. Look.\nPASS*: 9 reports wait.\n", entries, None)[1] == 0
    assert t2.judge_numbers("A1. Look.\nPASS*: 8 reports wait.\n", entries, None)[1] == 1


def test_v5_with_two_patients_a_number_is_read_from_the_one_the_check_names():
    pilot = Records("pilot-records.json")
    ref = next(k for k, r in pilot.data.items() if k.startswith("Observation/")
               and r["subject"]["reference"] == BRENNAN and "ApoB" in t2.record_names(r))
    n = pilot.data[ref]["valueQuantity"]["value"]
    section = ("- fact: %s name.0.family = \"Calder\"\n- fact: %s name.0.family = \"Brennan\"\n- value: ApoB %s = %s "
               "valueQuantity.value\n" % (CALDER, BRENNAN, n, ref))
    entries, _ = t2.parse_entries(section)
    assert t2.judge_numbers("B1. Open Brennan's chart.\nPASS*: ApoB %s.\n" % n, entries, pilot)[1] == 0
    lines, bad = t2.judge_numbers("A1. Open Calder's chart.\nPASS*: ApoB %s.\n" % n, entries, pilot)
    assert bad == 1 and CALDER in lines[0] and BRENNAN not in lines[0]


def test_v6_main_judges_the_numbers_and_off_is_said(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "cmp"
    (repo / "src").mkdir(parents=True)
    (repo / "src/a.tsx").write_text("x\n")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "b"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    p = tmp_path / "p.md"
    p.write_text("# T\n\n## BUILD CHECK\n- typed: \"x y z\"\n\n=====\nA1. Look.\nPASS*: ApoB 131.\n=====\n")
    monkeypatch.setenv("T2_PROMPT_WALK", "off")
    monkeypatch.delenv("T2_PROMPT_VALUES", raising=False)
    argv = [str(p), "--source", str(repo), "--ref", "HEAD", "--no-store"]
    assert t2.main(argv) == 1 and "number 131 in check A1's PASS line" in capsys.readouterr().out
    monkeypatch.setenv("T2_PROMPT_VALUES", "off")
    assert t2.main(argv) == 0 and "not judged (T2_PROMPT_VALUES=off)" in capsys.readouterr().out
