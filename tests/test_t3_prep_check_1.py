# filename: tests/test_t3_prep_check_1.py
"""[T3-PREP-CHECK-1] S7-CORE-92 Lane OE5 (dream DR-2026-12-20-3; D-S7CORE91-07 E-3; L-900, L-901). Fixtures only: a fake
FHIR reader with get / search and nothing else — no server, no sign-in, no env file.
  TP-1  default: the tester's open encounters listed, a patient with no encounter offered, READY names the open ones
  TP-2  no fresh patient ⇒ NOT READY, seed one
  TP-3  --patient: ready with no encounter, NOT READY with one
  TP-4  --resume: ready only with an open encounter AND a passed rehearsal on that same patient; the newest one counts
  TP-5  --resume with only another patient's (the twin's) rehearsal, a failed one, or no open encounter ⇒ NOT READY
  TP-6  --rehearsal FILE counts when it names the patient and says Outcome; another patient's file ⇒ NOT READ
  TP-7  a real clinician's id as tester, a :3002 / :8112 base ⇒ NOT READ before any call; a record naming one is left out
  TP-8  a reader that fails ⇒ exit 2, never ready
  TP-9  the script's source holds no write call
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
SRC = ROOT / "scripts" / "t3_prep_check.py"
if SRC.exists():
    import t3_prep_check as tp  # noqa: E402

CFG = {"medplum": "http://localhost:8103/", "journey_practice_owner": "Practitioner/tester-1"}


@pytest.fixture(autouse=True)
def _there():
    assert SRC.exists(), "scripts/t3_prep_check.py is missing"


def pat(pid, given="Neil", **kw):
    return {"resourceType": "Patient", "id": pid, "name": [{"given": [given], "family": "Test"}], "gender": "male",
            "birthDate": "1970-01-01", **kw}


def enc(eid, pid, **kw):
    return {"resourceType": "Encounter", "id": eid, "status": "in-progress", "subject": {"reference": "Patient/" + pid},
            "meta": {"lastUpdated": "2026-12-19T15:21:00Z"}, **kw}


class Fhir:
    def __init__(self, patients=(), open_=(), seen=()):
        self.p, self.open, self.seen, self.calls = {p["id"]: p for p in patients}, list(open_), set(seen), []

    def get(self, path):
        self.calls.append(path)
        return self.p[path.split("/")[1]]

    def search(self, rtype, **q):
        self.calls.append((rtype, q))
        if rtype == "Patient":
            return list(self.p.values())
        if "participant" in q:
            assert q["participant"] == "Practitioner/tester-1" and "in-progress" in q["status"]
            return self.open
        pid = q["patient"].split("/")[1]
        return [{"id": "e"}] if pid in self.seen or pid in [e["subject"]["reference"][8:] for e in self.open] else []


def run(tmp, fhir, *argv, cfg=CFG):
    out = []
    return tp.main(list(argv), fhir=fhir, cfg=cfg, work=tmp, say=out.append), "\n".join(out)


def t1(tmp, stamp, twin, outcome="PASS", steps=()):
    (tmp / ("t1-%s.json" % stamp)).write_text(json.dumps({
        "outcome": outcome, "twin": twin, "started_at": "2026-12-%sT05:00:00" % stamp, "summary": "T1 %s" % outcome,
        "steps": list(steps)}))


def test_tp1_default(tmp_path):
    f = Fhir([pat("a"), pat("b", "Owen"), pat("c", "Carl")], [enc("e1", "a"), enc("e2", "b")])
    rc, out = run(tmp_path, f)
    assert rc == 0, out
    assert "open encounters: 2" in out and "Encounter/e1" in out and "Encounter/e2" in out
    assert "READY — fresh Patient/c (the default); name the 2 open encounter(s)" in out


def test_tp2_no_fresh(tmp_path):
    rc, out = run(tmp_path, Fhir([pat("a")], [enc("e1", "a")]))
    assert rc == 1 and "NOT READY" in out and "seed one" in out


@pytest.mark.parametrize("seen, rc", [((), 0), (("a",), 1)])
def test_tp3_patient(tmp_path, seen, rc):
    got, out = run(tmp_path, Fhir([pat("a")], seen=seen), "--patient", "a")
    assert got == rc and ("NOT READY" in out) is bool(rc)


def test_tp4_resume(tmp_path):
    t1(tmp_path, "18", "a", "FAIL")
    t1(tmp_path, "19", "a")
    rc, out = run(tmp_path, Fhir([pat("a")], [enc("e1", "a")]), "--resume", "Patient/a")
    assert rc == 0 and "last rehearsal on Patient/a: 2026-12-19 05:00 · PASS" in out, out


def test_tp5_resume_not_ready(tmp_path):
    f = Fhir([pat("a")], [enc("e1", "a")])
    t1(tmp_path, "19", "twin")
    rc, out = run(tmp_path, f, "--resume", "a")
    assert rc == 1 and "no rehearsal on Patient/a itself" in out
    t1(tmp_path, "20", "a", "FAIL", [{"name": "sign", "outcome": "FAIL", "error": "blocked by F17"}])
    rc, out = run(tmp_path, f, "--resume", "a")
    assert rc == 1 and "first FAIL sign: blocked by F17" in out and "did not pass" in out
    t1(tmp_path, "21", "z")
    rc, out = run(tmp_path, f, "--resume", "z")
    assert rc == 1 and "no open encounter with Patient/z" in out


def test_tp6_rehearsal_file(tmp_path):
    f = Fhir([pat("pt-a")], [enc("e1", "pt-a")])
    r = tmp_path / "t2.md"
    r.write_text("# T2 on Patient/pt-a\n- Outcome: PASS 8/8\n")
    rc, out = run(tmp_path, f, "--resume", "pt-a", "--rehearsal", str(r))
    assert rc == 0 and "PASS 8/8" in out, out
    r.write_text("# T2 on Patient/pt-b\n- Outcome: PASS\n")
    rc, out = run(tmp_path, f, "--resume", "pt-a", "--rehearsal", str(r))
    assert rc == 2 and "does not name Patient/pt-a" in out


def test_tp7_never_the_real_clinician(tmp_path):
    f = Fhir([pat("a")])
    rc, out = run(tmp_path, f, "--tester", "824403cc-0000")
    assert rc == 2 and not f.calls and "NOT READ" in out
    for port in ("3002", "8112"):
        assert run(tmp_path, f, cfg={**CFG, "medplum": "http://localhost:%s/" % port})[0] == 2 and not f.calls
    theirs = {"generalPractitioner": [{"reference": "Practitioner/824403cc-1"}]}
    f = Fhir([pat("a", "Hidden", **theirs), pat("c", "Carl")], [enc("e1", "a")])
    rc, out = run(tmp_path, f)
    assert rc == 0 and "Hidden" not in out and "1 record(s) naming a real clinician left out" in out and "fresh Patient/c" in out


def test_tp8_reader_fails(tmp_path):
    class Down(Fhir):
        def search(self, *a, **k):
            raise OSError("refused")
    rc, out = run(tmp_path, Down())
    assert rc == 2 and "NOT READ — OSError" in out and "READY —" not in out


def test_tp9_no_write_call():
    assert not re.search(r"\b(POST|PUT|PATCH|DELETE|urlopen|Request|write_text|subprocess)\b", SRC.read_text())
