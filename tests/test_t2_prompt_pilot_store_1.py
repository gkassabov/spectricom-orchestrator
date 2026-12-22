"""[T2-PROMPT-PILOT-STORE-1] George 2026-12-22 13:12 ET (S7-CORE-93): six pilot facts of the 12-22 prompt were "NOT JUDGED".

  P-1  --app :3006 reads the pilot's store, and its facts are judged; --app :3004 never does
  P-2  a client in any other project: refused, nothing read; one that cannot sign in: not judged
  P-3  GET only, through pilot_t1's client; a missing record is "not found", any other failure "not judged"
  P-4  the pilot T1's clinician login is known by its Practitioner in the pilot store
  P-5  a git read that is refused or fails is "not judged", never "not in the build source"
  P-6  … and while a live route's tree refuses the read, the same commit is read from a `git archive` copy
"""
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t2_records import CALDER, PILOT_PROMPT, Records, t2  # noqa: E402
import pilot_t1  # noqa: E402

PROJECT = "fac84705-a345-4d61-91fb-4cea7cc4b2b5"
OWNER = "Practitioner/7140f001-4774-489a-8b66-04bd46625f1b"


class FakeFhir:
    base = "http://pilot.invalid/"

    def __init__(self, records=None, fail=None):
        self.records, self.fail, self.paths = records or Records("pilot-records.json"), fail, []

    def token(self):
        if self.fail == "token":
            raise pilot_t1.StepFail("no pilot admin client in the p2 env file")
        return "t"

    def get(self, path):
        self.paths.append(path)
        got = self.records.get(path)
        if self.fail == "get":
            raise pilot_t1.StepFail("GET %s → HTTP 500" % path)
        if got is None:
            raise pilot_t1.StepFail("GET %s → HTTP 404" % path)
        return got


def store(fhir=None, project=PROJECT, seen=None):
    def opener(req, timeout=0):
        if seen is not None:
            seen.append((req.get_method(), req.full_url))
        return io.BytesIO(json.dumps({"project": {"reference": "Project/" + project}}).encode())
    return t2.PilotStore(fhir=fhir or FakeFhir(), opener=opener)


@pytest.fixture
def argv(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    (repo / "src").mkdir(parents=True)
    (repo / "src/a.tsx").write_text("x\n")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "b"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    monkeypatch.setenv("T2_PROMPT_WALK", "off")
    return [str(PILOT_PROMPT), "--source", str(repo), "--ref", "HEAD"]


def test_p1_the_pilot_facts_are_judged(argv, capsys):
    assert t2.main(argv + ["--app", "http://localhost:3006"], pilot_factory=store) == 1      # no labels in the stand-in source
    out = capsys.readouterr().out
    assert "pilot store, project %s (GET only, through pilot_t1's client)" % PROJECT in out
    assert out.count("✅ fact ") == 5 and "✅ login marsh-pilot@spectricom.local" in out and "\n? " not in out
    assert "✅ fact %s name.0.family = \"Calder\"" % CALDER in out


def test_p1b_the_dev_app_never_opens_the_pilot(argv, capsys):
    def never():
        raise AssertionError("the pilot store was opened")
    dev = Records("dev-records.json")
    t2.main(argv, store_factory=lambda *a: dev, pilot_factory=never)
    assert "dev store" in capsys.readouterr().out and dev.paths


def test_p2_another_project_is_refused_and_nothing_is_read(argv, capsys):
    fhir = FakeFhir()
    code = t2.main(argv + ["--app", "http://localhost:3006"], pilot_factory=lambda: store(fhir, t2.DEV_PROJECT))
    assert code == 2 and fhir.paths == [] and "refused, nothing read" in capsys.readouterr().out
    code = t2.main(argv + ["--app", "http://localhost:3006"], pilot_factory=lambda: store(FakeFhir(fail="token")))
    assert code == 2 and "the pilot store cannot be read" in capsys.readouterr().out


def test_p3_get_only_and_what_a_failure_means():
    seen = []
    s = store(seen=seen)
    assert s.project() == s.want_project == PROJECT and seen == [("GET", "http://pilot.invalid/auth/me")]
    assert s.get(CALDER)["id"] == CALDER.split("/")[1] and s.get("Patient/none") is None
    with pytest.raises(t2.StoreError):
        store(FakeFhir(fail="get")).get(CALDER)


def test_p4_the_pilot_login():
    s = store()
    assert OWNER in s.login("marsh-pilot@spectricom.local") and s.login("nobody@spectricom.local") is None


def test_p6_under_a_live_route_the_same_commit_is_read_from_a_copy(tmp_path, monkeypatch):
    repo, real = tmp_path / "cmp", subprocess.run
    (repo / "src" / "__tests__").mkdir(parents=True)
    (repo / "src/a.tsx").write_text("<b>Start visit</b>\n")
    (repo / "src/__tests__/b.tsx").write_text("<b>Only in a test</b>\n")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "b"]):
        real(["git", "-C", str(repo), *args], check=True)
    (repo / "src/a.tsx").write_text("<b>Only in the working tree</b>\n")

    def run(cmd, *a, **k):
        if "grep" in cmd and str(repo) in cmd:
            return subprocess.CompletedProcess(cmd, 2, "", "live-git-guard: refused\n")
        return real(cmd, *a, **k)
    monkeypatch.setattr(t2.subprocess, "run", run)
    src = t2.Source(repo, "HEAD")
    assert src.files_with("start visit") == {"src/a.tsx": "src/a.tsx:1: <b>Start visit</b>"}
    assert src.files_with("Only in") == {}, "neither a test file nor the working tree"


def test_p5_a_refused_source_read_is_not_judged_never_not_in_the_build(monkeypatch):
    """12-22 13:43: under a live route the git guard refused `git grep`; every label read "not in the build source"."""
    real = subprocess.run

    def run(cmd, *a, **k):
        if "grep" in cmd:
            return subprocess.CompletedProcess(cmd, 2, "", "live-git-guard: refused\n")
        return real(cmd, *a, **k)
    monkeypatch.setattr(t2.subprocess, "run", run)
    code, lines = t2.check('## BUILD CHECK\n- label: "Start visit"\n\n=====\nLook at "Start visit".\n=====\n',
                           t2.Source(Path("/nowhere"), "HEAD"), None)
    assert code == 2 and lines[0].startswith("? label 'Start visit' — the build source cannot be read: git grep"), lines
