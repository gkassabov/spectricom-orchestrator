# filename: tests/test_prefire_grant_denyword_1.py
"""[PREFIRE-GRANT-DENYWORD-1] Kanban 1304 — prefire's RULE #8 grant reader matches its deny words (ASKED / OPEN /
PENDING / TBD / OWED / REFUSED / DENIED / NOT GRANTED) against the grant's own words, never the file names it grants.

S7-CORE-76 Lane L2: 1277 LPA-ORDERABLE-1's grant LPA-G1b was refused because the file it grants is named
`labs-grid-order-open-hides-1.test.tsx` ("open").
  D1 the 1277 grant line (verbatim) grants its file (refused at HEAD).
  D2 a deny word in the grant's own words still refuses — bare, in a code span that names no path, or beside a path
     inside one span; a `Searches:` line still never grants; a line with no `Granted: George` still never grants.
  D3 a path holding each deny word is granted, `:<lines>` suffix included.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prefire  # noqa: E402

# Verbatim: ~/_eos/s7core76/briefs/0000001277-lpa-orderable-1.md line 58.
G1277 = ('GRANT LPA-G1b — Granted: George 2026-11-28 10:13 ET "yes on ra 1-8" (as LPA-G1, the same pin) — '
         '`src/components/labs/__tests__/labs-grid-order-open-hides-1.test.tsx`.')
OPEN_FILE = "src/components/labs/__tests__/labs-grid-order-open-hides-1.test.tsx"
GO = 'GRANT X-G1 — Granted: George 2026-12-08 21:57 ET "keep authoring" — '


def grants(tmp_path, *lines):
    p = tmp_path / "b.md"
    p.write_text("# X-1\n\n## RULE #8\n" + "\n".join(lines) + "\n\n## STOP\n(a) x.\n", encoding="utf-8")
    return prefire.rule8_grants(p)


def test_D1_the_1277_grant_line_grants_its_file(tmp_path):
    assert grants(tmp_path, G1277) == ([OPEN_FILE], [])


@pytest.mark.parametrize("line", [
    GO + "OPEN until Dr K answers — `src/a/x.test.ts`.",
    GO + "`src/a/x.test.ts` — NOT GRANTED yet.",
    GO + "`src/a/x.test.ts` (status: `PENDING`).",
    GO + "`src/a/x.test.ts OWED` .",
    GO + "TBD.",
])
def test_D2_a_deny_word_in_the_grants_own_words_still_refuses(tmp_path, line):
    granted, pending = grants(tmp_path, line)
    assert granted == [] and pending == [line.strip()[:120]]


def test_D2_a_searches_line_and_a_line_without_granted_george_never_grant(tmp_path):
    assert grants(tmp_path, "Searches: GRANT Granted: George `src/a/x.test.ts`") == ([], [])
    granted, pending = grants(tmp_path, "GRANT X-G1 — asked of George — `src/a/x.test.ts`")
    assert granted == [] and len(pending) == 1


@pytest.mark.parametrize("name", ["asked", "open", "pending", "tbd", "owed", "refused", "denied"])
def test_D3_a_path_holding_a_deny_word_is_granted(tmp_path, name):
    path = "src/lib/%s-state/__tests__/%s-1.test.ts" % (name, name.upper())
    assert grants(tmp_path, GO + "`%s:12-40`." % path) == ([path], [])
