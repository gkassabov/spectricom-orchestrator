"""[PREFIRE-ASK-NOT-GO-1] Kanban 1052, SCA-ORCH-PREFIRE-ASK-HEADER-AS-GO-1, L-584, rule (p) → #10 — OPX-3: a `## George go:`
line that says ASK / asked / asking / not given is no go (1050's /tmp prefire printed OPX-3 ✅ on "ASK OPX3-MN"), like the
placeholders 0640837 already refuses (OWED, pending, …); an id that only spells one of the words (PREFIRE-ASK-NOT-GO-1,
OPX3-MN) is a name, not a placeholder; George's quoted words are never judged; a go quoting George with a time passes.
  A1 the 1050 ASK line, verbatim, is refused naming 'ASK'.
  A2 each ask word, alone and in a sentence that also says "go", is refused naming the word.
  A3 the words 0640837 already refuses (OWED, pending) are still refused — the 1052 line in its pending shape too.
  A4 controls pass: 1052's own go line, a quoted go with a time, an id spelling ASK, "ask" inside George's quote.
  A5 the fallback clause (`## Briefs:` George … go) with ASK is refused too; a later ASK line refuses the brief."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prefire  # noqa: E402
import pytest  # noqa: E402
import yaml  # noqa: E402

FIVE = ("## Operability & safety\n"
        "- **Telemetry:** each new assertion prints one line per brief in prefire output and the fire log.\n"
        "- **Failure mode + degraded path:** an unreadable input fails closed, said on the line.\n"
        "- **Rollback / kill switch:** `PREFIRE_OPEX=off`; revert = one commit.\n"
        "- **Agent permissions (Rule of Two):** n/a — deterministic code, no agent runtime change.\n"
        "- **PHI & protected paths:** none — reads brief text and canon file names only.\n\n")

# Verbatim: ~/_eos/s7core65/briefs/0000001050-soap-check-med-name-1.md.pre-grant:15 (the line prefire passed, L-584).
ASK_1050 = ("## George go: ASK OPX3-MN: `src/lib/clinical/soap-check/check-soap-draft.ts` and its new test "
            "`src/lib/clinical/soap-check/__tests__/soap-check-med-name-1.test.ts` (OPX-3 paths, `src/lib/clinical/**`) — "
            "George's named go needed before READY. Rec: go — one reader changed (the medication-use reading the D3 check "
            "already owns), pure function, no chart write.")
GO_1052 = '## George go: George 2026-11-28 09:35 ET "OA-1 yes" — OPX-3 for prefire.py (Kanban 1052 PREFIRE-ASK-NOT-GO-1)'


@pytest.fixture(autouse=True)
def canon(tmp_path, monkeypatch):
    d = tmp_path / "canon"
    d.mkdir()
    (d / "SCP_Kanban_v0-1.md").write_text("| # | Item | State |\n|---|---|---|\n| 393 | x | READY |\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(d), "repos": {}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.delenv("PREFIRE_OPEX", raising=False)
    return d


def brief(tmp_path, header, allowed="`src/lib/clinical/x.ts`") -> Path:
    p = tmp_path / "b.md"
    p.write_text("#!queue model=claude-opus-5-5 effort=xhigh repo=clinical-mp\n\n# X-1 — fixture\n\n"
                 "## Kanban: SCP_Kanban row 393\n## Estimated runtime: 60-90 min\n## Test scope: targeted (D-S7CORE30-05)\n"
                 + header + "\n" + FIVE + "## 0 · FIRST STEP\nRead.\n\n## 2 · ALLOWED FILES\n%s\n\n## STOP\n(a) x.\n" % allowed,
                 encoding="utf-8")
    return p


def opx3(path: Path) -> prefire.OpexVerdict:
    return prefire.check_george_go(path, prefire.allowed_paths(path))


def refused(text: str, why: str) -> str:
    return ("OPX-3 ❌ NEVER-AUTONOMOUS — ALLOWED FILES name protected path(s) src/lib/clinical/x.ts "
            "(src/lib/clinical/**) and the brief's George go is not a go: '%s' (%s) — any non-go text reads as no go "
            "(D-S7CORE50-27)" % (text[:80], why))


def test_A1_the_1050_ask_line_is_refused_naming_ASK(tmp_path):
    b = brief(tmp_path, ASK_1050 + "\n")
    v = opx3(b)
    print("[A1]", v.line)
    assert not v.ok and v.line == refused(ASK_1050, "placeholder 'ASK'")
    assert v.line in prefire.check(b)
    assert prefire.george_go(b) is None and prefire.george_go_verdict(b) == (None, "placeholder 'ASK'")


@pytest.mark.parametrize("text, why", [
    ("ASK", "placeholder 'ASK'"),
    ("ASK OA-1 — rec: go", "placeholder 'ASK'"),
    ("asked 09:20, rec go", "placeholder 'asked'"),
    ("George asked at 09:20 — go expected", "placeholder 'asked'"),
    ("asking George — rec: go", "placeholder 'asking'"),
    ("not given — rec: go", "placeholder 'not given'"),
    ("George's go not given yet", "placeholder 'not given'"),
])
def test_A2_each_ask_word_is_refused_with_its_reason(tmp_path, text, why):
    h = "## George go: " + text
    v = opx3(brief(tmp_path, h + "\n"))
    print("[A2]", text, "→", v.line[-90:])
    assert not v.ok and v.line == refused(h, why)


@pytest.mark.parametrize("text, why", [
    ("OWED — George's go needed before enqueue", "placeholder 'OWED'"),
    ("pending — rec: go", "placeholder 'pending'"),
    ("George's named go pending (Kanban 1052 PREFIRE-ASK-NOT-GO-1) — rec go", "placeholder 'pending'"),
])
def test_A3_the_placeholders_already_refused_stay_refused(tmp_path, text, why):
    h = "## George go: " + text
    v = opx3(brief(tmp_path, h + "\n"))
    assert not v.ok and v.line == refused(h, why)


@pytest.mark.parametrize("header", [
    GO_1052,
    '## George go: George 2026-11-28 09:35 ET "OA-1 yes"',
    '## George go: 09:35 "yes" (Kanban 1052 PREFIRE-ASK-NOT-GO-1; Bug SCA-ORCH-PREFIRE-ASK-HEADER-AS-GO-1)',
    '## George go: 2026-11-28 08:16 "all recs, ask Dr K after the wrap-up" (OPX3-MN)',
    "## George go: D-S7CORE65-19 (OPX3-MN)",
])
def test_A4_controls_pass(tmp_path, header):
    v = opx3(brief(tmp_path, header + "\n"))
    print("[A4]", v.line[:120])
    assert v.ok, v.line


def test_A4_the_1052_go_line_is_the_pass_text(tmp_path):
    v = opx3(brief(tmp_path, GO_1052 + "\n"))
    assert v.line.endswith("— George go: '%s'" % GO_1052[:100])


@pytest.mark.parametrize("header", ["## Briefs: 1 (George go ASK)", "## Briefs: 1 (George go, asked 09:20)"])
def test_A5_fallback_clause_with_an_ask_word_is_refused(tmp_path, header):
    v = opx3(brief(tmp_path, header + "\n"))
    assert not v.ok, v.line
    assert ("(placeholder 'ASK')" in v.line) or ("(placeholder 'asked')" in v.line), v.line


def test_A5_a_later_ask_line_refuses_the_brief(tmp_path):
    v = opx3(brief(tmp_path, GO_1052 + "\n## George go: ASK OPX3-MN (Part B)\n"))
    assert not v.ok and v.line == refused("## George go: ASK OPX3-MN (Part B)", "placeholder 'ASK'")


def test_go_text_problem_reads_ids_as_names():
    assert prefire._go_text_problem("D-S7CORE65-19 (Kanban 1052 PREFIRE-ASK-NOT-GO-1)") is None
    assert prefire._go_text_problem("ASK OPX3-MN") == "placeholder 'ASK'"
    assert prefire._go_text_problem("D-S7CORE65-19 — asked again") == "placeholder 'asked'"


# Verbatim go lines from queue/done that say "ask" / "asked" in Gemma's prose beside George's timed quote (the corpus
# check in the brief's DRY RUN: 13 such done briefs); each is a go and must stay one.
GO_690 = ('## George go: George 2026-11-13 12:38 "go on 690" (D-S7CORE53-01), in reply to Gemma\'s ask for the by-name go '
          'on `orchestrator.py` + `queue_daemon.py` (OPX-3 `protected.orchestrator`) with M1–M3 folded — the by-name go for both files.')
GO_729 = ('## George go: George 2026-11-16 23:45 "5 gos: the T1 fixes S, D, P-1, P-2, plus the 699 guard. yes to all." '
          '(D-S7CORE55, session-log 23:45) — GO BY NAME for: `src/lib/agentic-runtime/tools.ts` (agent runtime, OPX-2/OPX-3), '
          'and RULE #8 grants by name on the safety tests named under RULE #8 "GRANTED (George 23:45)" (crisis / item-9 '
          'class — never under the mechanical-pin line). All grants asked below are GRANTED by name.')


@pytest.mark.parametrize("header", [GO_690, GO_729])
def test_A6_a_timed_quote_of_george_beside_ask_prose_is_still_a_go(tmp_path, header):
    v = opx3(brief(tmp_path, header + "\n"))
    assert v.ok, v.line


# ── B · the E1 standing go (George 2026-11-28 10:13 ET "yes on ra 1-8", D-S7CORE57-01) ─────────────────────────────
STANDING = ('## George go: George 2026-11-28 10:13 ET "yes on ra 1-8" — E1 standing go (D-S7CORE57-01) for '
            '`src/lib/clinical/x.ts`')


def test_B1_the_standing_go_line_passes_opx3(tmp_path):
    v = opx3(brief(tmp_path, STANDING + "\n"))
    print("[B1]", v.line[:140])
    assert v.ok and v.line.endswith("— George go: '%s'" % STANDING[:100])


def test_B2_a_standing_go_without_george_time_and_words_is_refused(tmp_path):
    h = "## George go: E1 standing go (D-S7CORE57-01) for `src/lib/clinical/x.ts`"
    v = opx3(brief(tmp_path, h + "\n"))
    print("[B2]", v.line[-120:])
    assert not v.ok and "the E1 standing go line carries no George time stamp" in v.line


@pytest.mark.parametrize("allowed, named", [
    ("`src/lib/clinical/x.ts` · `.env.local`", ".env.local (*.env*)"),
    ("`src/lib/clinical/x.ts` · `scripts/ensure-member-access-policy.ts`", "scripts/ensure-member-access-policy.ts"),
    ("`src/lib/clinical/x.ts` · `deploy/run.sh`", "deploy/run.sh (deploy/**)"),
])
def test_B3_the_standing_go_never_covers_the_never_list(tmp_path, allowed, named):
    v = opx3(brief(tmp_path, STANDING + "\n", allowed=allowed))
    print("[B3]", v.line[:170])
    assert not v.ok and "the E1 standing go (D-S7CORE57-01) does not cover" in v.line and named in v.line


def test_B3_a_standing_go_line_naming_dr_ks_stack_is_refused(tmp_path):
    h = STANDING + " and the :3002 rebuild"
    v = opx3(brief(tmp_path, h + "\n"))
    assert not v.ok and "the go line names :3002" in v.line


def test_B4_a_named_go_still_covers_a_secrets_path(tmp_path):
    v = opx3(brief(tmp_path, '## George go: George 2026-11-28 10:20 ET "go on .env.local for 1099"\n',
                   allowed="`src/lib/clinical/x.ts` · `.env.local`"))
    assert v.ok, v.line


def rule8_brief(tmp_path, lines: str) -> Path:
    p = tmp_path / "r8.md"
    p.write_text("# X\n\n## RULE #8\n" + lines + "\n\n## STOP\n(a) x.\n", encoding="utf-8")
    return p


def test_B5_rule8_a_standing_grant_line_is_counted(tmp_path):
    line = ('- GRANT `src/lib/clinical/__tests__/x.test.ts:12` — the pin moves one line — Granted: George 2026-11-28 '
            '10:13 ET "yes on ra 1-8"')
    granted, pending = prefire.rule8_grants(rule8_brief(tmp_path, line))
    print("[B5]", granted, pending)
    assert granted == ["src/lib/clinical/__tests__/x.test.ts"] and pending == []


def test_B5_rule8_a_standing_grant_on_the_never_list_is_not_counted(tmp_path):
    line = ('- GRANT `scripts/ensure-member-access-policy.test.ts:40` — Granted: George 2026-11-28 10:13 ET "yes on ra '
            '1-8" (E1 standing go, D-S7CORE57-01)')
    granted, pending = prefire.rule8_grants(rule8_brief(tmp_path, line))
    print("[B5 never]", pending)
    assert granted == [] and pending and "the E1 standing go does not cover" in pending[0]


def test_B5_rule8_a_named_grant_is_unchanged(tmp_path):
    line = '- GRANT `scripts/ensure-member-access-policy.test.ts:40` — Granted: George 2026-11-28 10:30 "grant G-9"'
    granted, pending = prefire.rule8_grants(rule8_brief(tmp_path, line))
    assert granted == ["scripts/ensure-member-access-policy.test.ts"] and pending == []
