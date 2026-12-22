"""[T2-PROMPT-LOGIN-EMAIL-1] George 2026-12-14 14:22 ET (S7-CORE-84): every T2 / pre-T3 prompt names the provider's login
email in its sign-in rule — "make sure u add these instructions to the synth prompts going forward … don't make me
remind u over and over".

12-14: the T2 K6 prompt had to drop sit-chen-park@spectricom.local from its sign-in rule, because the `login:` entry
searched Practitioner?email and her email lives on the User (the dev client gets 403 on User / ProjectMembership).
  LE-1  a synth login (the build's SYNTH_ACCOUNTS, at the ref) whose practitionerIdentifier a dev-store Practitioner
        carries ⇒ login ✅, exit 0
  LE-2  the identifier on no dev-store Practitioner ⇒ exit 1
  LE-3  an email the synth accounts do not list ⇒ exit 1, naming the accounts file
  LE-4  the accounts are read at the ref, never the working tree; no other field of an entry is ever printed
  LE-5  a sign-in rule naming no email ⇒ exit 1, SIGNIN with the FIX
  LE-6  an email on the sign-in rule with no `- login:` entry ⇒ exit 1, naming the entry to add
  LE-7  no sign-in line ⇒ the rule says nothing; the Practitioner-email path still passes
  LE-8  T2_PROMPT_LOGIN=off ⇒ not judged, said
A temp git repo stands in for clinical-mp; a fake store answers the FHIR reads. No network.
"""
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import t2_prompt_check as t2  # noqa: E402

EMAIL = "sit-chen-park@spectricom.local"
SECRET = "pw-never-printed-77"
ACCOUNTS = ("const SYNTH_ACCOUNTS = [\n"
            "  {\n    email: 'sit-vance@spectricom.local',\n    password: '%s',\n"
            "    practitionerIdentifier: 'SYNTH-PROV-009',\n    firstName: 'Greg',\n    lastName: 'Vance',\n  },\n"
            "  {\n    email: '%s',\n    password: '%s',\n    practitionerIdentifier: 'SYNTH-PROV-007',\n"
            "    firstName: 'Maya',\n    lastName: 'Chen-Park',\n  },\n];\n" % (SECRET, EMAIL, SECRET))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def src(tmp_path):
    repo = tmp_path / "cmp"
    files = {"src/components/Home.tsx": "<button>Start visit</button>\n", t2.SYNTH_ACCOUNTS_FILE: ACCOUNTS}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    (repo / t2.SYNTH_ACCOUNTS_FILE).write_text(ACCOUNTS.replace(EMAIL, "nobody@spectricom.local"))   # never read
    return t2.Source(repo, git(repo, "rev-parse", "HEAD"))


class FakeStore:
    def __init__(self, email_total=0, idents=("SYNTH-PROV-007",)):
        self.email_total, self.idents, self.paths = email_total, idents, []

    def project(self):
        return t2.DEV_PROJECT

    def get(self, path):
        self.paths.append(path)
        rtype, _, q = path.partition("?")
        qs = dict(urllib.parse.parse_qsl(q))
        if rtype == "Practitioner" and "email" in qs:
            return {"total": self.email_total}
        if rtype == "Practitioner" and "identifier" in qs:
            return {"total": 1 if qs["identifier"] in self.idents else 0}
        return None


def prompt(sign="Sign in yourself at http://localhost:3004/signin. Click the email box, type %s, then press the page's "
                "buttons as it asks; the browser fills the password." % EMAIL, login="- login: %s\n" % EMAIL):
    return ("# T2\n\n## BUILD CHECK\n- label: \"Start visit\"\n%s\n=====\n- %s\nPress \"Start visit\".\n=====\n"
            % (login, sign))


class TestLE1to4SynthLogin:
    def test_le1_a_synth_login_whose_practitioner_is_in_the_store_is_ready(self, src):
        code, lines = t2.check(prompt(), src, FakeStore())
        assert code == 0, "\n".join(lines)
        assert any(l.startswith("✅ login %s — synth login → Practitioner identifier SYNTH-PROV-007: 1" % EMAIL)
                   for l in lines), "\n".join(lines)
        assert any(l.startswith("✅ SIGNIN") for l in lines)

    def test_le2_an_identifier_on_no_store_practitioner_is_exit_1(self, src):
        code, lines = t2.check(prompt(), src, FakeStore(idents=()))
        assert code == 1 and any(l.startswith("❌ login %s — synth login → Practitioner identifier SYNTH-PROV-007: 0"
                                              % EMAIL) for l in lines), "\n".join(lines)

    def test_le3_an_email_the_synth_accounts_do_not_list_is_exit_1(self, src):
        other = "sit-nobody@spectricom.local"
        code, lines = t2.check(prompt(sign="Sign in as %s." % other, login="- login: %s\n" % other), src, FakeStore())
        assert code == 1
        assert any(l.startswith("❌ login %s" % other) and t2.SYNTH_ACCOUNTS_FILE in l for l in lines), "\n".join(lines)

    def test_le4_the_accounts_are_read_at_the_ref_and_no_other_field_is_printed(self, src):
        assert t2.synth_login_identifier(src, EMAIL) == "SYNTH-PROV-007"
        assert t2.synth_login_identifier(src, "nobody@spectricom.local") is None, "the working tree is never read"
        assert t2.synth_login_identifier(None, EMAIL) is None
        _, lines = t2.check(prompt(), src, FakeStore())
        assert SECRET not in "\n".join(lines) and "password" not in "\n".join(lines).lower()

    def test_le4b_the_practitioner_email_path_still_wins_first(self, src):
        store = FakeStore(email_total=1, idents=())
        code, lines = t2.check(prompt(), src, store)
        assert code == 0 and any(l.startswith("✅ login %s — 1 Practitioner(s) with that email" % EMAIL) for l in lines)
        assert not any("identifier" in p for p in store.paths)


class TestLE5to7SignInRule:
    def test_le5_a_sign_in_rule_with_no_email_is_refused_with_the_fix(self, src):
        text = prompt(sign="Sign in yourself at http://localhost:3004/signin. Choose the browser's saved sign-in for "
                           "Dr. Chen-Park.", login="")
        code, lines = t2.check(text, src, FakeStore())
        assert code == 1, "\n".join(lines)
        bad = [l for l in lines if l.startswith("❌ SIGNIN")]
        assert len(bad) == 1 and "names no login email" in bad[0] and "FIX:" in bad[0] and "- login:" in bad[0]

    def test_le6_an_email_on_the_sign_in_rule_needs_its_login_entry(self, src):
        code, lines = t2.check(prompt(login="- typed: \"%s\"\n" % EMAIL), src, FakeStore())
        assert code == 1
        assert any(l.startswith("❌ SIGNIN the sign-in rule names %s but no `- login:` entry" % EMAIL)
                   and "add `- login: %s`" % EMAIL in l for l in lines), "\n".join(lines)

    @pytest.mark.parametrize("line", ["Signed in as me, quote the greeting.", "Log in yourself.",
                                      "Open http://localhost:3004/signin first.", "Before you sign in, read this."])
    def test_le6b_every_spelling_of_a_sign_in_line_is_judged(self, src, line):
        text = prompt(sign=line, login="")
        code, lines = t2.check(text, src, FakeStore())
        assert code == 1 and any(l.startswith("❌ SIGNIN") for l in lines), (line, lines)

    def test_le7_no_sign_in_line_is_not_judged_here(self, src):
        text = "# T2\n\n## BUILD CHECK\n- label: \"Start visit\"\n\n=====\nPress \"Start visit\".\n=====\n"
        code, lines = t2.check(text, src, FakeStore())
        assert code == 0 and not any("SIGNIN" in l for l in lines), "\n".join(lines)

    def test_le7b_sign_and_submit_is_not_a_sign_in_line(self, src):
        text = "# T2\n\n## BUILD CHECK\n- label: \"Start visit\"\n\n=====\nPress \"Start visit\", then Sign and submit.\n=====\n"
        code, lines = t2.check(text, src, FakeStore())
        assert code == 0 and not any("SIGNIN" in l for l in lines), "\n".join(lines)


class TestLE8Off:
    def test_le8_the_off_switch_is_said_and_skips_the_rule(self, src, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv(t2.LOGIN_VAR, "off")
        monkeypatch.setenv(t2.CHOICES_VAR, "off")
        monkeypatch.setenv("T2_PROMPT_WALK", "off")          # TP1-G1: this test judges the older rules only
        p = tmp_path / "p.md"
        p.write_text(prompt(sign="Sign in yourself with the saved sign-in.", login=""))
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref],
                       store_factory=lambda *a: FakeStore()) == 0
        out = capsys.readouterr().out
        assert "sign-in login email not judged (T2_PROMPT_LOGIN=off)" in out and "SIGNIN" not in out

    def test_le8b_check_judges_by_default(self, src):
        code, _ = t2.check(prompt(sign="Sign in yourself with the saved sign-in.", login=""), src, FakeStore())
        assert code == 1
        code, _ = t2.check(prompt(sign="Sign in yourself with the saved sign-in.", login=""), src, FakeStore(),
                           login_rule=False)
        assert code == 0
