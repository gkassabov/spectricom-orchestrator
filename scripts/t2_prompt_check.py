#!/usr/bin/env python3
# filename: scripts/t2_prompt_check.py
"""[T2-PROMPT-BUILD-CHECK-1] Is every thing a T2 prompt names really in the build and the dev store? Exit 0 only then.

Why (retro S7-CORE-78 fix 2; George 2026-12-10 15:55 ET "G1-5 Aligned", G-1; enforces D-S7CORE78-03): on 12-09 four T2
hand-overs blocked in one afternoon — a visit type that did not fit, a Longevity initial consultation that starts only
from a booked visit with intake, estradiol / progesterone choices that were never built — ≈ 3.5 of George's hours. The
T2 class has 8 written lessons and still recurs: prose does not hold, so a script does. Gemma says a T2 prompt is
"ready" ONLY when this exits 0 on it.

The prompt carries a `## BUILD CHECK` section (outside the block George copies) — one bullet per named thing:
  - label: "Start visit" | "Begin visit"        a UI label (any one of the quoted alternatives; … matches anything)
  - visit-type: "Longevity initial consultation" the build's visit type (its source line is printed: gates show)
  - medicine: "estradiol"                        a medicine the build offers
  - regimen: "estradiol patch 0.0375 mg/24 h"    a regimen / order set the build offers
        label / visit-type / medicine / regimen: found in the build source at the build's commit (git grep, src/ and
        server/, tests and sit/ excluded); `…` splits a label into pieces that must all be in one file
  - plan: "HRT — menopausal hormone therapy"     an active PlanDefinition whose title contains it (dev store)
  - fact: Patient/1308c5e1-…                     the resource exists (dev store, GET)
  - fact: Patient/1308c5e1-… contains "sulfa"    … and its JSON contains the text (case-insensitive)
  - fact: Patient/1308c5e1-… name.0.family = "Hartwell"   … and the value at the dotted path equals it
  - count: MedicationRequest?subject=Patient/1308c5e1-…&status=active == 0     a search's total (==, >=, <=, >, <)
  - login: sit-chen-park@spectricom.local        a Practitioner with that email exists (dev store), or the build's
                                                  synth login with that email (src/lib/synth/seed-script.ts at the
                                                  build's commit) names a practitionerIdentifier a dev-store
                                                  Practitioner carries — the login's email lives on the User, which
                                                  the dev client cannot read (403)
  - typed: "Starting menopausal hormone …"       words the agent types: nothing to find, listed so it is covered
  - driver-waiver: "Begin visit" — <why, 3+ words>   [T2-PROMPT-CHOICES-1] a choice the T1 driver does not make, declared
  - agreed: "he stops lisinopril" = DocumentReference/a8d92ac8-… "stop the lisinopril"   [T2-PROMPT-WAYS-1] what the prompt says
                                                  was agreed, and the words of the visit's transcript that say so
Coverage — the script also reads the prompt itself (outside BUILD CHECK) and refuses anything named there that no
entry covers: every "double-quoted" or “curly-quoted” text, every `<Type>/<id>` reference, every email, every
medicine-looking phrase (`<words> <number> mg|mcg|g|mL|IU|units`), and the words "visit type" with no visit-type entry.

  python3 scripts/t2_prompt_check.py <prompt.md> [--source DIR] [--ref REF | --app URL] [--store URL]
                                     [--env-file FILE] [--project ID] [--no-store] [--json]
Defaults: --source = clinical-mp's project_dir (config/repos.yaml); --ref = the `sha` of <--app>/build-info.json
(--app http://localhost:3004 — the build George's agent will use); --store http://localhost:8103/; --env-file
<source>/.env (MEDPLUM_CLIENT_ID / MEDPLUM_CLIENT_SECRET, read, never printed); --project the dev project
4ca5c6cd-a81f-43c0-b6c9-6d2e19ae20c3 — the store's login must be in it, else nothing is read (the pilot's only for
--app :3006, never Dr K's). Read-only: git grep / git show, and HTTP GET (the token exchange aside). The live checkout's working tree is
never read — the ref is (rule B).
[T2-PROMPT-CHOICES-1] Kanban (backlog 1493; retro 12-04 → 12-11 §13, E-4 as code, #24, L-770: 12-10 J5 BLOCKED — the
prompt said Confirm, the AI lines also needed Remove / Dismiss; RA-3): the choices the prompt tells the agent to make
(a quoted text after press / click / tap / choose / select / pick / tick / untick / answer, and the quoted texts chained
after it by , / | or and then) are checked against the T1 driver's own choices — scripts/pilot_t1.py's click / clicktext /
check / select / decide texts and scripts/pilot_t1_driver.mjs's AI-line loop (Confirm, Remove, Dismiss). Refused (exit
1): a choice the driver never makes (of alternatives joined by "or", one is enough); a prompt naming one of the AI-line
choices but not all three; a prompt that signs (the driver's Sign press) without the Longevity question's answer the
driver gives before it ("Enrol"). A deliberate choice beyond T1 is declared `- driver-waiver: "<choice>" — <why>` (listed,
not failed). The driver unreadable ⇒ exit 2 (fails closed); T2_PROMPT_CHOICES=off ⇒ not judged (said). T3r prompts are
checked the same way.
[T2-PROMPT-BUILD-STAMP-1] dream DR-2026-12-13-4 (George 2026-12-13 06:34 ET "Aligned on all DRs"; L-683): on 12-12
George's T2 K3K4 J11–J13 failed on a tab opened before the 16:06 rebuild — the agent tested a build it was not served.
So a prompt pins its build: one `- build: <sha>` entry (7+ hex). Judged when the ref is the served one (no --ref): the
build <--app> serves must be that sha — else "stale build", NOT ready; the prompt (outside BUILD CHECK) carries step 0 —
a line naming build-info.json and the sha's first 7 — in which the agent types <app>/build-info.json into ITS OWN tab
and stops on another sha; and the prompt never tells the agent to open, close or switch a tab (George 2026-12-12: "the
prompts resets the tab and kills everything" — the agent runs inside a tab). --ref given ⇒ the stamp is not judged,
said; T2_PROMPT_STAMP=off ⇒ not judged, said.
[T2-PROMPT-LOGIN-EMAIL-1] George 2026-12-14 14:22 ET (S7-CORE-84): every T2 / pre-T3 prompt names the provider's
login email in its sign-in rule ("make sure u add these instructions to the synth prompts going forward … don't
make me remind u over and over"). So a prompt whose text (outside BUILD CHECK) has a sign-in line (sign in / signed
in / log in / /signin) is refused unless one such line names an email, and every email on a sign-in line has its
own `- login:` entry. Only the email and the practitionerIdentifier are read from the synth accounts; nothing else
in an entry is kept or printed. T2_PROMPT_LOGIN=off ⇒ the sign-in rule is not judged (said).
[T2-PROMPT-VALUES-1] George 2026-12-22 13:12 ET ("you've messed up the last multiple T prompts - why? can't you improve
and be less slopy?"): T2 A3 expected hs-CRP 3.28; the patient's own record reads 1.21. So every number in a PASS line
(dates, times, ids and codes aside) has an entry that reads it from the prompt's own patient (a `fact: Patient/<id>`):
  - value: hs-CRP 1.21 = Observation/2d1e8b8d-… valueQuantity.value     the record is that patient's, its name holds the
                                                  words before the number (when given), and the value at the path equals it
  (a `count: … == N` on that patient also covers the number N.)  T2_PROMPT_VALUES=off ⇒ not judged (said).
[T2-PROMPT-WALKED-1] same ruling: "General plan" is in the build but not on a visit with a booked reason; "pick the first
diagnosis it offers" offered none. A label in the source proves nothing about the screen. So every press / click / choose /
pick / tick / type step has a line scripts/t2_walk.py wrote, on the build the prompt pins, on a TWIN of its patient:
  - walk-proof: <prompt>.<twin>.walk.json <sha256>          the walk's record (one per patient of the prompt)
  - walked: A5 type "Assessment & Plan" — textbox … ; twin Patient/… ; build …
Refused: no proof, a changed or older-build proof, a twin that is the patient himself, a patient of Dr K's, or not the
same GP / visit type / booked reason, and any step the walk did not find on its screen (what the screen offered is
printed). A step in an "if …" sentence may read "not shown" when the walk looked and its condition never arose.
T2_PROMPT_WALK=off ⇒ not judged (said).
[T2-PROMPT-PILOT-STORE-1] --app http://localhost:3006 reads the PILOT's store, GET only, through scripts/pilot_t1.py's
client, and only when that login is in the pilot's project (12-22: six pilot facts were "NOT JUDGED").
Exit: 0 every entry found and everything named covered — say "ready" · 1 something missing or uncovered — NOT ready ·
2 not judged (usage, no BUILD CHECK section, the source / ref / build-info / store / login / project unusable).
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable, Optional

import yaml

HERE = Path(__file__).resolve().parent
REPOS_CONFIG = HERE.parent / "config" / "repos.yaml"
DEV_PROJECT = "4ca5c6cd-a81f-43c0-b6c9-6d2e19ae20c3"
DEFAULT_APP = "http://localhost:3004"
DEFAULT_STORE = "http://localhost:8103/"
EXIT_READY, EXIT_NOT_READY, EXIT_NOT_JUDGED = 0, 1, 2
RULING = "D-S7CORE78-03 (George 2026-12-09 13:45 ET), T2-PROMPT-BUILD-CHECK (George 2026-12-10 15:55 ET G-1)"
SOURCE_KINDS = ("label", "visit-type", "medicine", "regimen")
STORE_KINDS = ("plan", "fact", "count", "login", "value")
WALKED, WALK_PROOF = "walked", "walk-proof"        # [T2-PROMPT-WALKED-1] written by scripts/t2_walk.py
WAIVER = "driver-waiver"                          # [T2-PROMPT-CHOICES-1] a declared choice beyond the T1 driver
STAMP = "build"                                   # [T2-PROMPT-BUILD-STAMP-1] the build the prompt was written for
AGREED = "agreed"                                 # [T2-PROMPT-WAYS-1]
KINDS = SOURCE_KINDS + STORE_KINDS + ("typed", WAIVER, STAMP, WALKED, WALK_PROOF, AGREED)
VALUES_VAR, WALK_VAR = "T2_PROMPT_VALUES", "T2_PROMPT_WALK"
VALUES_RULE = "George 2026-12-22 13:12 ET (S7-CORE-93), T2-PROMPT-VALUES-1"
WALK_RULE = "George 2026-12-22 13:12 ET (S7-CORE-93), T2-PROMPT-WALKED-1"
WALK_SCHEMA = 1
REFUSED_OWNERS = ("824403cc", "ab0def82", "39cfb6a7")      # Dr K's accounts: never a twin's owner
PILOT_APP = "http://localhost:3006"                        # [T2-PROMPT-PILOT-STORE-1]
STAMP_VAR = "T2_PROMPT_STAMP"
STAMP_RULE = "dream DR-2026-12-13-4 (George 2026-12-13 06:34 ET), T2-PROMPT-BUILD-STAMP-1; L-683"
LOGIN_VAR = "T2_PROMPT_LOGIN"
LOGIN_RULE = "George 2026-12-14 14:22 ET (S7-CORE-84), T2-PROMPT-LOGIN-EMAIL-1"
SYNTH_ACCOUNTS_FILE = "src/lib/synth/seed-script.ts"     # SYNTH_ACCOUNTS: email → practitionerIdentifier
_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_TAB = re.compile(r"\b(?:open|opens|opening|close|closes|closing|switch(?:es|ing)?\s+to|reload|refresh)\s+"
                  r"(?:(?:a|the|this|that|another|new|its|your)\s+){0,2}tabs?\b|\bnew\s+tab\b|\bctrl\s*\+\s*[tw]\b",
                  re.IGNORECASE)
CHOICES_VAR = "T2_PROMPT_CHOICES"
CHOICES_RULE = "E-4 (George 2026-12-10, retro 12-04→12-11 #24 / L-770), T2-PROMPT-CHOICES-1"
DRIVER_PY, DRIVER_MJS = HERE / "pilot_t1.py", HERE / "pilot_t1_driver.mjs"
WAIVER_MIN_WORDS = 3
EXCLUDE = (":(exclude)**/__tests__/**", ":(exclude)**/*.test.*", ":(exclude)**/*.spec.*", ":(exclude)sit/**",
           ":(exclude)**/__fixtures__/**", ":(exclude)**/__mocks__/**")

_SECTION = re.compile(r"^##\s*BUILD CHECK\b.*$", re.IGNORECASE | re.MULTILINE)
_ENTRY = re.compile(r"^\s*[-*]\s*(?P<kind>[a-z][a-z-]*)\s*:\s*(?P<rest>.+?)\s*$")
_QUOTED = re.compile(r'"([^"\n]+)"|“([^”\n]+)”')
_REF = re.compile(r"\b([A-Z][A-Za-z]{2,40})/([0-9a-f]{8}(?:-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?)\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_DOSE = re.compile(r"\b((?:[A-Za-z][A-Za-z-]+ ){0,2}[A-Za-z][A-Za-z-]+),? (\d+(?:\.\d+)?) ?(mg|mcg|µg|g|mL|ml|IU|units?)\b")
_VISIT_TYPE = re.compile(r"\bvisit type\b", re.IGNORECASE)
_FACT = re.compile(r'^(?P<ref>[A-Z][A-Za-z]+/[\w-]+)(?:\s+contains\s+"(?P<text>[^"]+)"|\s+(?P<path>[\w.]+)\s*=\s*"(?P<value>[^"]*)")?$')
_COUNT = re.compile(r"^(?P<query>[A-Z][A-Za-z]+\?\S*)\s*(?P<op>==|>=|<=|>|<)\s*(?P<n>\d+)$")
_DOSE_STOP = {"patch", "tablet", "tablets", "capsule", "capsules", "cream", "daily", "night", "nights", "bedtime",
              "at", "and", "the", "her", "his", "takes", "take", "some", "with", "every", "once", "twice", "dose"}
_ELLIPSIS = re.compile(r"\s*(?:…|\.\.\.)\s*")
_SIGNIN = re.compile(r"\bsign(?:s|ed|ing)?\s+(?:yourself\s+)?in\b|/signin\b|\blog(?:s|ged|ging)?\s*in\b",
                     re.IGNORECASE)
_ACCOUNT = re.compile(r"email:\s*['\"](?P<email>[^'\"\s]+)['\"][^{}]*?practitionerIdentifier:\s*['\"]"
                      r"(?P<ident>[^'\"\s]+)['\"]")


def norm(s: str) -> str:
    return " ".join(_ELLIPSIS.sub(" … ", s).replace("’", "'").lower().split()).strip(" .,:;")


def quoted_all(text: str) -> list[str]:
    return [a or b for a, b in _QUOTED.findall(text)]


def split_prompt(text: str) -> tuple[Optional[str], str]:
    """(the BUILD CHECK section's text or None, the rest of the prompt). The section is the heading's run of bullet
    and blank lines: the first other line (a heading, the ===== fence, prose) ends it."""
    m = _SECTION.search(text)
    if not m:
        return None, text
    lines = text[m.end():].split("\n")
    keep = 1                                    # the heading line's own remainder
    for line in lines[1:]:
        if line.strip() and not _ENTRY.match(line) and not line.startswith((" ", "\t")):
            break
        keep += 1
    section = "\n".join(lines[:keep])
    return section, text[:m.start()] + "\n".join(lines[keep:])


def parse_entries(section: str) -> tuple[list[dict], list[str]]:
    """([{kind, rest, values, line}], problems)."""
    entries, problems = [], []
    for raw in section.splitlines():
        m = _ENTRY.match(raw)
        if not m:
            continue
        kind, rest = m.group("kind"), m.group("rest")
        if kind not in KINDS:
            problems.append("BUILD CHECK line has an unknown kind %r: %s" % (kind, raw.strip()))
            continue
        values = quoted_all(rest) if kind in SOURCE_KINDS + ("plan", "typed", WAIVER, WALKED) else [rest.strip("` ")]
        if kind == STAMP:
            values = [v.lower() for v in values]
        if not values:
            problems.append("BUILD CHECK %s line names nothing in quotes: %s" % (kind, raw.strip()))
            continue
        if kind == WAIVER and len(re.findall(r"[A-Za-z0-9][\w'-]*", _QUOTED.sub(" ", rest))) < WAIVER_MIN_WORDS:
            problems.append("BUILD CHECK driver-waiver line gives no reason (%d+ words after the quotes): %s"
                            % (WAIVER_MIN_WORDS, raw.strip()))
            continue
        entries.append({"kind": kind, "rest": rest, "values": values, "line": raw.strip()})
    return entries, problems


# ── the build source, at a ref (never the working tree) ────────────────────────────────────────────────────────────
class SourceError(Exception):
    pass


class Source:
    def __init__(self, path: Path, ref: str):
        self.path, self.ref = Path(path), ref
        self._copy: Optional[tempfile.TemporaryDirectory] = None

    def _grep(self, where: Path, ref: list, fragment: str):
        return subprocess.run(["git", "-C", str(where), "grep", "-n", "-i", "-F", "-e", fragment, *ref, "--", "src",
                               "server", *EXCLUDE], capture_output=True, text=True)

    def copy(self) -> Optional[Path]:
        """The commit's src/ and server/ in a folder of our own (`git archive`), once: while a route is live in this
        checkout the live-git guard refuses `git grep` there and names this copy as the way to read it."""
        if self._copy is None:
            self._copy = tempfile.TemporaryDirectory(prefix="t2-source-")
            tar = Path(self._copy.name) / "s.tar"
            for cmd in (["git", "-C", str(self.path), "archive", "-o", str(tar), self.ref],
                        ["tar", "-xf", str(tar), "-C", self._copy.name], ["rm", "-f", str(tar)],
                        ["git", "-C", self._copy.name, "init", "-q"], ["git", "-C", self._copy.name, "add", "-A"]):
                if subprocess.run(cmd, capture_output=True, text=True).returncode != 0:
                    return None
        return Path(self._copy.name)

    def usable(self) -> Optional[str]:
        r = subprocess.run(["git", "-C", str(self.path), "rev-parse", "--verify", "--quiet", self.ref + "^{commit}"],
                           capture_output=True, text=True)
        return None if r.returncode == 0 else "%s is not a commit in %s" % (self.ref, self.path)

    def show(self, rel: str) -> Optional[str]:
        """One file's text at the ref (never the working tree), or None."""
        r = subprocess.run(["git", "-C", str(self.path), "show", "%s:%s" % (self.ref, rel)],
                           capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def files_with(self, fragment: str) -> dict[str, str]:
        """{path: first matching line} for each source file (src/, server/; no tests) holding `fragment`."""
        r, own = self._grep(self.path, [self.ref], fragment), False
        if r.returncode not in (0, 1) and self.copy():       # 1 = no match; else refused (a live route's tree) or failed
            r, own = self._grep(self.copy(), [], fragment), True
        if r.returncode not in (0, 1):
            raise SourceError("git grep in %s: %s" % (self.path, (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])
                                                      [0][:60]))
        out: dict[str, str] = {}
        for line in r.stdout.splitlines():
            parts = (["", *line.split(":", 2)] if own else line.split(":", 3))      # <ref>:<path>:<n>:<text>
            if len(parts) == 4 and parts[1] not in out:
                out[parts[1]] = "%s:%s: %s" % (parts[1], parts[2], parts[3].strip()[:160])
        return out


def find_in_source(src: Source, value: str) -> Optional[str]:
    """The first source line holding `value` (… splits it into pieces that must all be in one file), or None."""
    pieces = [p.strip(" ,") for p in _ELLIPSIS.split(value) if len(p.strip(" ,")) >= 2]
    if not pieces:
        return None
    hits = None
    for p in pieces:
        found = src.files_with(p)
        hits = found if hits is None else {k: v for k, v in hits.items() if k in found}
        if not hits:
            return None
    return sorted(hits.values())[0]


def synth_login_identifier(source: Optional[Source], email: str) -> Optional[str]:
    """[T2-PROMPT-LOGIN-EMAIL-1] The practitionerIdentifier the build's synth accounts give this login email, or
    None. Only the email and the identifier are matched; no other field of an entry is kept or returned."""
    text = source.show(SYNTH_ACCOUNTS_FILE) if source is not None else None
    for m in _ACCOUNT.finditer(text or ""):
        if m.group("email").lower() == email.lower():
            return m.group("ident")
    return None


# ── the dev store, GET only ────────────────────────────────────────────────────────────────────────────────────────
class StoreError(Exception):
    pass


class Store:
    """Medplum FHIR through a client login: one token POST, then GET only."""

    def __init__(self, base: str, client_id: str, secret: str, opener: Callable = urllib.request.urlopen):
        self.base = base if base.endswith("/") else base + "/"
        self._cid, self._sec, self._open = client_id, secret, opener
        self._tok, self._at = None, 0.0

    def _token(self) -> str:
        if self._tok and time.time() - self._at < 1200:
            return self._tok
        if not self._cid or not self._sec:
            raise StoreError("no MEDPLUM_CLIENT_ID / MEDPLUM_CLIENT_SECRET in the env file")
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self._cid,
                                       "client_secret": self._sec}).encode()
        try:
            with self._open(urllib.request.Request(self.base + "oauth2/token", data=body), timeout=20) as r:
                self._tok, self._at = json.load(r)["access_token"], time.time()
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            raise StoreError("the store's token exchange failed (%s)" % type(e).__name__) from None
        return self._tok

    def _get(self, url: str) -> Optional[dict]:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + self._token()}, method="GET")
        try:
            with self._open(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            raise StoreError("GET %s → HTTP %d" % (url.split("?")[0], e.code)) from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise StoreError("GET %s failed (%s)" % (url.split("?")[0], type(e).__name__)) from None

    def project(self) -> Optional[str]:
        me = self._get(self.base + "auth/me") or {}
        ref = ((me.get("project") or {}).get("reference") or "") if isinstance(me, dict) else ""
        return ref.split("/")[-1] or (me.get("project") or {}).get("id")

    def get(self, path: str) -> Optional[dict]:
        return self._get(self.base + "fhir/R4/" + path)


class PilotStore:
    """[T2-PROMPT-PILOT-STORE-1] The pilot's store, GET only, through scripts/pilot_t1.py's client (its token exchange
    aside). `project()` first: main reads nothing more unless it is the pilot's own project."""
    label = "the pilot store"

    def __init__(self, fhir=None, cfg: Optional[dict] = None, opener: Callable = urllib.request.urlopen):
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import pilot_refresh
        import pilot_t1
        self._t1, self.cfg = pilot_t1, cfg or pilot_t1.t1_config()
        self.fhir, self._open = fhir or pilot_t1.Fhir(self.cfg), opener
        self.want_project = pilot_refresh.config()["project"]

    def project(self) -> Optional[str]:
        try:
            req = urllib.request.Request(self.fhir.base + "auth/me",
                                         headers={"Authorization": "Bearer " + self.fhir.token()}, method="GET")
            with self._open(req, timeout=20) as r:
                me = json.load(r)
        except (self._t1.StepFail, urllib.error.URLError, OSError, ValueError, KeyError) as e:
            raise StoreError("the pilot client cannot sign in (%s)" % type(e).__name__) from None
        proj = me.get("project") or {}
        return (proj.get("reference") or "").split("/")[-1] or proj.get("id")

    def get(self, path: str) -> Optional[dict]:
        try:
            return self.fhir.get(path)
        except self._t1.StepFail as e:
            if re.search(r"HTTP (404|410)$", str(e)):
                return None
            raise StoreError(str(e)) from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise StoreError("GET %s failed (%s)" % (path.split("?")[0], type(e).__name__)) from None

    def login(self, email: str) -> Optional[str]:
        """The pilot T1 driver's own clinician login: its Practitioner is in the store."""
        if email.lower() != str(self.cfg.get("clinician_email", "")).lower():
            return None
        res = self.get(self.cfg["owner"])
        return "the pilot T1's clinician login → %s" % self.cfg["owner"] if res else None


def env_values(path: Path, keys: tuple) -> dict:
    out = {}
    try:
        for ln in Path(path).read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.strip().split("=", 1)
                if k in keys:
                    out[k] = v.strip().strip("'\"")
    except OSError:
        pass
    return out


def _dotted(obj, path: str):
    for part in path.split("."):
        if isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        elif isinstance(obj, dict) and part in obj:
            obj = obj[part]
        else:
            return None
    return obj


def _total(store, query: str) -> Optional[int]:
    b = store.get(query + ("&" if "?" in query else "?") + "_summary=count")
    return b.get("total") if isinstance(b, dict) and isinstance(b.get("total"), int) else None


_VALUE = re.compile(r"^(?P<what>.*?)\s*(?<![\w.])(?P<n>\d+(?:\.\d+)?)\s*=\s*(?P<ref>[A-Z][A-Za-z]+/[\w-]+)\s+(?P<path>[\w.]+)$")


def alnum(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def record_names(res: dict) -> list[str]:
    """What a record calls itself: its code's text and displays."""
    code = res.get("code") if isinstance(res.get("code"), dict) else {}
    return [x for x in [code.get("text"), *[c.get("display") for c in code.get("coding") or []]] if x]


def owner_of(res: dict) -> str:
    """`Patient/<id>` of the record's patient, or ""."""
    if res.get("resourceType") == "Patient":
        return "Patient/%s" % res.get("id")
    return ((res.get("subject") or res.get("patient") or {}).get("reference") or "")


def same_number(a, b) -> bool:
    try:
        return not isinstance(a, bool) and Decimal(str(a)) == Decimal(str(b))
    except InvalidOperation:
        return False


def judge_value(v: str, store, patients: list[str]) -> tuple[bool, str]:
    """[T2-PROMPT-VALUES-1] the number is what the named record of the prompt's own patient holds at the path."""
    m = _VALUE.match(v.replace('"', ""))
    if not m:
        return False, "value line is not `<name> <number> = <Type>/<id> <path>`"
    res = store.get(m.group("ref"))
    if not isinstance(res, dict) or not res.get("resourceType"):
        return False, "%s not found" % m.group("ref")
    if owner_of(res) not in patients:
        return False, "%s is a record of %s, not of the prompt's own patient (%s)" % (
            m.group("ref"), owner_of(res) or "nobody", ", ".join(patients) or "no `fact: Patient/<id>` entry")
    names, what = record_names(res), m.group("what").strip(" ,:")
    if what and names and not any(alnum(what) in alnum(n) for n in names):
        return False, "%s is %s, not %s" % (m.group("ref"), " / ".join(names[:2]), what)
    got = _dotted(res, m.group("path"))
    return same_number(got, m.group("n")), "%s: %s = %s (the prompt says %s)" % (
        (names or [res["resourceType"]])[0], m.group("path"), got, m.group("n"))


def judge_store(e: dict, store, source: Optional[Source] = None,
                patients: Optional[list] = None) -> tuple[bool, str]:
    kind, v = e["kind"], e["values"][0]
    if kind == "plan":
        b = store.get("PlanDefinition?" + urllib.parse.urlencode({"title:contains": v, "status": "active",
                                                                  "_count": "5"}))
        titles = [x["resource"].get("title") for x in (b or {}).get("entry", []) if "resource" in x]
        return (bool(titles), "active PlanDefinition: %s" % "; ".join(map(str, titles)) if titles
                else "no active PlanDefinition title contains %r" % v)
    if kind == "login":
        n = _total(store, "Practitioner?" + urllib.parse.urlencode({"email": v}))
        if n:
            return True, "%s Practitioner(s) with that email" % n
        own = store.login(v) if hasattr(store, "login") else None     # [T2-PROMPT-PILOT-STORE-1]
        if own:
            return True, own
        ident = synth_login_identifier(source, v)       # [T2-PROMPT-LOGIN-EMAIL-1]
        if ident is None:
            return False, ("no Practitioner with that email, and the build's synth accounts (%s) name no login %s"
                           % (SYNTH_ACCOUNTS_FILE, v))
        m = _total(store, "Practitioner?" + urllib.parse.urlencode({"identifier": ident}))
        return (bool(m), "synth login → Practitioner identifier %s: %s in the dev store" % (ident, m))
    if kind == "value":                                 # [T2-PROMPT-VALUES-1]
        return judge_value(v, store, patients or [])
    if kind == "count":
        m = _COUNT.match(v)
        if not m:
            return False, "count line is not `<Type>?<query> <op> <n>`"
        n = _total(store, m.group("query"))
        want, op = int(m.group("n")), m.group("op")
        ok = n is not None and {"==": n == want, ">=": n >= want, "<=": n <= want, ">": n > want,
                                "<": n < want}[op]
        return ok, "total %s (wanted %s %d)" % (n, op, want)
    m = _FACT.match(v)
    if not m:
        return False, "fact line is not `<Type>/<id>[ contains \"…\" | <path> = \"…\"]`"
    res = store.get(m.group("ref"))
    if not isinstance(res, dict) or not res.get("resourceType"):
        return False, "%s not found" % m.group("ref")
    if m.group("text"):
        ok = m.group("text").lower() in json.dumps(res, ensure_ascii=False).lower()
        return ok, ("contains %r" if ok else "does not contain %r") % m.group("text")
    if m.group("path"):
        got = _dotted(res, m.group("path"))
        ok = str(got).strip().lower() == m.group("value").strip().lower()
        return ok, "%s = %r" % (m.group("path"), got)
    return True, "%s exists" % m.group("ref")


# ── coverage: what the prompt names that no entry covers ───────────────────────────────────────────────────────────
def uncovered(rest: str, entries: list[dict]) -> list[str]:
    vals = [norm(x) for e in entries for x in e["values"]]
    lines = " ".join(e["line"].lower() for e in entries)
    out = []
    for q in quoted_all(rest):
        n = norm(q)
        if len(n) >= 3 and not any(n == v or (len(v) >= 3 and (n in v or v in n)) for v in vals):
            out.append('quoted "%s"' % q)
    for t, i in _REF.findall(rest):
        if ("%s/%s" % (t, i)).lower() not in lines:
            out.append("reference %s/%s" % (t, i))
    for em in _EMAIL.findall(rest):
        if em.lower() not in lines:
            out.append("email %s" % em)
    for words, num, unit in _DOSE.findall(rest):
        toks = [w for w in re.findall(r"[a-z][a-z-]{4,}", words.lower()) if w not in _DOSE_STOP]
        if toks and not any(w in lines for w in toks):
            out.append("medicine-like %r" % ("%s %s %s" % (words, num, unit)))
    if _VISIT_TYPE.search(rest) and not any(e["kind"] == "visit-type" for e in entries):
        out.append('the words "visit type" with no visit-type entry')
    seen, uniq = set(), []
    for o in out:
        if o not in seen:
            seen.add(o)
            uniq.append(o)
    return uniq


# ── [T2-PROMPT-CHOICES-1] the T1 driver's choices, read from its own source ────────────────────────────────────────
_DRV_OP = re.compile(r'\{"op": "(?:click|clicktext|check|select)"[^{}]*?\{?\s*"(?:text|label)": "([^"]+)"')
_DRV_DECIDE = re.compile(r'"op": "decide".*?\}\)', re.DOTALL)
_DRV_LOOP = re.compile(r"for \(const name of \[([^\]]*)\]\)")
_CHOICE = re.compile(r'\b(?:press|click|tap|choose|select|pick|tick|untick|answer)\b[^"“”\n.;]{0,40}?["“]([^"”\n]+)["”]',
                     re.IGNORECASE)
_CHAIN = re.compile(r'(?P<sep>(?:\s|,|/|\||\bor\b|\band\b|\bthen\b)*)["“](?P<q>[^"”\n]+)["”]', re.IGNORECASE)
_ARROWS = re.compile(r"[→▸›»]+")


def choice_norm(s: str) -> str:
    return norm(_ARROWS.sub(" ", s))


class Driver:
    """What the T1 driver chooses: `choices` {normalised: as written}; `review` the AI-line loop's buttons, in order;
    `sign` the Sign press; `longevity` the boxes its sign step ticks before it (the Longevity question)."""

    def __init__(self, choices: dict, review: list, sign: Optional[str], longevity: list):
        self.choices, self.review, self.sign, self.longevity = choices, review, sign, longevity


def driver_choices(py: Path = DRIVER_PY, mjs: Path = DRIVER_MJS) -> tuple[Optional[Driver], str]:
    """(the driver, "") or (None, why it cannot be read) — read from the source, never run."""
    try:
        py_text, mjs_text = Path(py).read_text(encoding="utf-8"), Path(mjs).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return None, "the T1 driver cannot be read (%s)" % e
    found = _DRV_OP.findall(py_text)
    for body in _DRV_DECIDE.findall(py_text):
        found += re.findall(r'"otherwise": "([^"]+)"', body) + re.findall(r'\["[^"]+", "([^"]+)"\]', body)
    loop = _DRV_LOOP.search(mjs_text)
    review = re.findall(r"'([^']+)'", loop.group(1)) if loop else []
    sign_body = py_text.split("    def sign(self)", 1)[1].split("\n    def ", 1)[0] if "    def sign(self)" in py_text else ""
    sign_ops = _DRV_OP.findall(sign_body)
    longevity = list(dict.fromkeys(re.findall(r'\{"op": "check", "label": "([^"]+)"', sign_body)))
    sign = next((t for t in reversed(sign_ops) if choice_norm(t).startswith("sign")), None)
    if not found or not review or not sign or not longevity:
        return None, ("the T1 driver's choices cannot be read from %s / %s (choices %d, AI-line loop %s, sign %s, "
                      "Longevity box %s)" % (Path(py).name, Path(mjs).name, len(found), review or "none", sign,
                                             longevity or "none"))
    choices = {}
    for t in found + review:
        choices.setdefault(choice_norm(t), t)
    return Driver(choices, review, sign, longevity), ""


def prompt_choices(rest: str) -> list[list[str]]:
    """The choices the prompt tells the agent to make: each a list of alternatives ("or" / | / slash between them)."""
    return [g for _, _, groups in iter_choices(rest) for g in groups]


def iter_choices(rest: str) -> list[tuple]:
    """[(start of the verb, end of the last quoted text, [alternatives, …])] for each choice the prompt names."""
    found: list[tuple] = []
    for m in _CHOICE.finditer(rest):
        out: list[list[str]] = []
        group, pos = [m.group(1)], m.end()
        out.append(group)
        while True:
            c = _CHAIN.match(rest, pos)
            if not c or "\n" in c.group("sep"):
                break
            sep = c.group("sep").lower()
            if re.search(r"\bor\b|\||/", sep):
                group.append(c.group("q"))
            else:
                group = [c.group("q")]
                out.append(group)
            pos = c.end()
        found.append((m.start(), pos, out))
    return found


def judge_choices(rest: str, entries: list[dict], driver: Driver) -> tuple[list[str], int]:
    """(report lines, how many refused) — every choice one the driver makes, the driver's linked choices whole."""
    waived = {choice_norm(v) for e in entries if e["kind"] == WAIVER for v in e["values"]}
    named = {choice_norm(q) for q in quoted_all(rest)} | waived
    lines, bad, seen, n = [], 0, set(), 0
    for alts in prompt_choices(rest):
        keys = [choice_norm(a) for a in alts]
        if tuple(keys) in seen:
            continue
        seen.add(tuple(keys))
        n += 1
        if any(k in driver.choices or k in waived for k in keys):
            continue
        bad += 1
        lines.append("❌ choice %s — the T1 driver never makes it (scripts/pilot_t1.py, pilot_t1_driver.mjs): mirror "
                     "the driver's choices, or declare `- driver-waiver: \"%s\" — <why>` (%s)"
                     % (" | ".join('"%s"' % a for a in alts), alts[0], CHOICES_RULE))
    review = [choice_norm(r) for r in driver.review]
    if any(r in named for r in review):
        missing = [driver.review[i] for i, r in enumerate(review) if r not in named]
        if missing:
            bad += 1
            lines.append("❌ the prompt names the AI-line review but not %s — the T1 driver presses %s on the AI lines "
                         "(%s)" % (", ".join('"%s"' % x for x in missing),
                                   ", then ".join('"%s"' % x for x in driver.review), CHOICES_RULE))
    if driver.sign and choice_norm(driver.sign) in {k for alts in prompt_choices(rest) for k in map(choice_norm, alts)}:
        missing = [x for x in driver.longevity if choice_norm(x) not in named]
        if missing:
            bad += 1
            lines.append("❌ the prompt signs (\"%s\") but never answers the Longevity question (%s) — the T1 driver "
                         "does, before Sign (%s)" % (driver.sign, ", ".join('"%s"' % x for x in missing), CHOICES_RULE))
    for e in entries:
        if e["kind"] == WAIVER:
            lines.append("· driver-waiver %s — declared beyond the T1 driver: %s" % (e["values"][0][:60], e["line"][:160]))
    if not bad:
        lines.append("✅ choices — %d named, each one the T1 driver makes or a declared driver-waiver (%s)"
                     % (n, CHOICES_RULE))
    return lines, bad


def judge_stamp(rest: str, entries: list[dict], served: Optional[str]) -> tuple[list[str], int, int]:
    """[T2-PROMPT-BUILD-STAMP-1] (lines, refused, unjudged) for the prompt's build stamp against the served sha."""
    lines, bad = [], 0
    stamps = [e["values"][0] for e in entries if e["kind"] == STAMP]
    if len(stamps) != 1 or not _SHA.match(stamps[0]):
        return ["❌ build stamp — %s: one `- build: <sha>` entry (7+ hex) pins the build the prompt was written for (%s)"
                % ("none" if not stamps else "malformed or more than one: %s" % stamps, STAMP_RULE)], 1, 0
    want = stamps[0]
    if served is None:
        return ["? build stamp %s — the served build-info.json is unreadable" % want[:12]], 0, 1
    if served.startswith(want) or want.startswith(served):
        lines.append("✅ build stamp %s — the app serves it" % want[:12])
    else:
        bad += 1
        lines.append("❌ build stamp %s — the app serves %s: a stale build; rebuild or re-stamp the prompt (%s)"
                     % (want[:12], served[:12], STAMP_RULE))
    if not any("build-info.json" in l and want[:7] in l.lower() for l in rest.splitlines()):
        bad += 1
        lines.append("❌ no step 0 — the prompt has no line where the agent types <app>/build-info.json into its own "
                     "tab and confirms %s (stop on another sha) (%s)" % (want[:7], STAMP_RULE))
    for m in _TAB.finditer(rest):
        bad += 1
        lines.append("❌ tab instruction %r — the agent runs inside a tab: it types each URL in its own tab, never "
                     "opens, closes, reloads or switches one (George 2026-12-12)" % m.group(0))
    return lines, bad, 0


def judge_signin(rest: str, entries: list[dict]) -> tuple[list[str], int]:
    """[T2-PROMPT-LOGIN-EMAIL-1] (report lines, refusals): a sign-in rule names the login email, and each email on a
    sign-in line has a `- login:` entry. A prompt with no sign-in line is not judged here."""
    sign = [ln for ln in rest.splitlines() if _SIGNIN.search(ln)]
    if not sign:
        return [], 0
    emails = sorted({em.lower() for ln in sign for em in _EMAIL.findall(ln)})
    if not emails:
        return ["❌ SIGNIN the prompt has a sign-in rule but names no login email — FIX: write the provider's login "
                "email into the sign-in rule (e.g. 'Click the email box, type sit-chen-park@spectricom.local, …') and "
                "add `- login: <that email>` to BUILD CHECK (%s)" % LOGIN_RULE], 1
    logins = {x.lower() for e in entries if e["kind"] == "login" for x in e["values"]}
    missing = [em for em in emails if em not in logins]
    if missing:
        return ["❌ SIGNIN the sign-in rule names %s but no `- login:` entry checks it — FIX: add `- login: %s` to "
                "BUILD CHECK (%s)" % (em, em, LOGIN_RULE) for em in missing], len(missing)
    return ["✅ SIGNIN the sign-in rule names the login email %s, checked by its login entry" % ", ".join(emails)], 0


# ── [T2-PROMPT-WAYS-1] what was agreed, which ways are open, when a send has failed ─────────────────────────────────
# S7-CORE-99 Lane OR101 (Kanban 2655 (2); RA-3: only adds refusals). Three rules left the Boot Card as "enforced by code" and were
# not: (a) E-4 of D-S7CORE79-09 (George 2026-12-10 21:54 ET): the "agreed" list is read against the visit's transcript: each part of
# a "we agreed: …" sentence (parts end with a semicolon) has an `- agreed:` entry, whose words stand in the transcript of a patient
# of this prompt; (b) D-S7CORE61-23 (1) (George 2026-11-24 08:35 ET): `http://` and the app's own menus only: no https:// address, and
# no step that opens an address other than the app's first page, /signin and /build-info.json; (c) the same ruling: a prompt with a
# step that sends says that no confirmation on the screen is a FAIL. T2_PROMPT_WAYS=off: not judged (said).
WAYS_VAR = "T2_PROMPT_WAYS"
WAYS_RULE = "T2-PROMPT-WAYS-1; D-S7CORE61-23 (1), D-S7CORE79-09 E-4"
_AGREED_SAID = re.compile(r"\bwe (?:have )?agreed(?: that| on)?\s*:\s*(?P<list>.+?)(?=\.(?:\s|$)|\n\s*\n|\Z)", re.IGNORECASE | re.DOTALL)
_AGREED_LINE = re.compile(r"""^["“](?P<item>[^"”]+)["”]\s*=\s*(?P<ref>[A-Z][A-Za-z]+/[\w-]+)\s+["“](?P<words>[^"”]+)["”]\s*$""")
_URL = re.compile(r"\bhttps?://[^\s\"'<>()`“”]+", re.IGNORECASE)
_OPEN_PATHS = ("", "/", "/signin", "/build-info.json")
_SENDS = re.compile(r"""\b(?:press|click|tap|hit|choose|select)\b[^.\n"“]{0,40}["“](?:Send|Reply|Submit message)\b"""
                    r"""|\bsend (?:the|this|that|it|him|her|them|a|your)\b""", re.IGNORECASE)
_NO_SIGN = re.compile(r"\b(?:no|without(?: an?| any)?)\s+(?:[\w-]+\s+){0,3}confirmation\b", re.IGNORECASE)


def _plain(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


def transcript_text(res: dict, store) -> str:
    """The words of a record: its own fields, and its attachments (inline, or the Binary it names)."""
    import base64
    out = [json.dumps(res, ensure_ascii=False)]
    for c in res.get("content") or []:
        a = c.get("attachment") if isinstance(c, dict) else None
        for data in [(a or {}).get("data")] + [(b or {}).get("data") for b in [store.get(re.sub(r"^.*?(Binary/[\w-]+).*$", r"\1", a["url"]))]
                                              if isinstance(b, dict)] if a and "Binary/" in str(a.get("url")) else [(a or {}).get("data")]:
            try:
                out.append(base64.b64decode(data or "").decode("utf-8", "replace"))
            except (ValueError, TypeError):
                continue
    return _plain(" ".join(out))


def judge_ways(rest: str, entries: list[dict], store) -> tuple[list[str], int, int]:
    """[T2-PROMPT-WAYS-1] (report lines, refusals, not judged)."""
    out, bad, unjudged = [], 0, 0
    listed = []
    for e in [e for e in entries if e["kind"] == AGREED]:
        m = _AGREED_LINE.match(e["rest"].strip("` "))
        if not m:
            bad += 1
            out.append('❌ AGREED line is not `"<what the prompt says>" = <Type>/<id> "<words of the transcript>"`: %s' % e["line"])
            continue
        listed.append((_plain(m.group("item")), m))
    parts = [p.strip(" ,\n") for m in _AGREED_SAID.finditer(rest) for p in m.group("list").split(";") if _plain(p)]
    for part in parts:
        if not any(item and item in _plain(part) for item, _ in listed):
            bad += 1
            out.append('❌ AGREED the prompt says "we agreed: %s" and no `- agreed:` entry reads it from the transcript (%s)' % (part[:90], WAYS_RULE))
    whole = _plain(" ; ".join(parts))
    patients = list(own_patients(entries))
    for item, m in listed:
        if item not in whole:
            bad += 1
            out.append('❌ AGREED "%s" is in BUILD CHECK, but the prompt does not say it was agreed (%s)' % (m.group("item")[:80], WAYS_RULE))
            continue
        if store is None:
            unjudged += 1
            out.append('? AGREED "%s" — no store (--no-store)' % m.group("item")[:80])
            continue
        try:
            res = store.get(m.group("ref"))
            words, text = _plain(m.group("words")), transcript_text(res, store) if isinstance(res, dict) else ""
        except StoreError as err:
            unjudged += 1
            out.append('? AGREED "%s" — %s' % (m.group("item")[:80], err))
            continue
        if not text or not isinstance(res, dict) or not res.get("resourceType"):
            why = "%s not found" % m.group("ref")
        elif patients and owner_of(res) not in patients:
            why = "%s is not a record of a patient of this prompt" % m.group("ref")
        elif len(words.split()) < 2 or words not in text:
            why = "%s does not hold the words %r" % (m.group("ref"), m.group("words")[:80])
        else:
            out.append('✅ AGREED "%s" — %s: %r' % (m.group("item")[:80], m.group("ref"), m.group("words")[:80]))
            continue
        bad += 1
        out.append('❌ AGREED "%s" — %s (%s)' % (m.group("item")[:80], why, WAYS_RULE))
    for m in _URL.finditer(rest):
        url = m.group(0).rstrip(".,;:")
        if _negated(rest, m.start()):
            continue
        path = re.sub(r"^https?://[^/?#]+", "", url, flags=re.IGNORECASE).split("?")[0].split("#")[0]
        if url.lower().startswith("https://"):
            bad += 1
            out.append("❌ WAYS the prompt names %s — http:// only (%s)" % (url[:90], WAYS_RULE))
        elif path not in _OPEN_PATHS:
            bad += 1
            out.append("❌ WAYS the prompt sends the agent to %s — the app's own menus only; an address is typed for the first page, "
                       "/signin and /build-info.json (%s)" % (url[:90], WAYS_RULE))
    sends = [m for m in _SENDS.finditer(rest) if not _negated(rest, m.start())]
    ruled = any("FAIL" in rest[slice(*_sentence(rest, m.start()))] for m in _NO_SIGN.finditer(rest))
    if sends and not ruled:
        bad += 1
        out.append("❌ WAYS the prompt has a step that sends (%s) and does not say that no confirmation on the screen is a FAIL — FIX: add "
                   "'A click with no on-screen confirmation is FAIL.' to its rules (%s)"
                   % (" ".join(rest[sends[0].start():sends[0].start() + 60].split()), WAYS_RULE))
    if not bad and not unjudged:
        out.append("✅ WAYS http:// and the app's menus only; %d agreed part(s) read; %s" % (
            len(parts), "a send with no confirmation is a FAIL" if sends else "no step sends"))
    return out, bad, unjudged


# ── the prompt's checks (A1, B2, …), its patients, its numbers and its steps ───────────────────────────────────────
_CHECK = re.compile(r"^\s*(?:#+\s*)?\**([A-Z]\d{1,2})[.):]\**\s", re.MULTILINE)
_CHECKS_END = re.compile(r"^\s*(?:REPORT\b|=====)", re.MULTILINE)
_PASS = re.compile(r"\bPASS\*?(?!\s*/)(?P<body>.*?)(?=\bFAIL\b|\n\s*\n|\n\s*[-*(]|\n\s*(?:REPORT|=====)|\Z)", re.DOTALL)
_FAIL = re.compile(r"\bFAIL:.*?(?=\n|\Z)")
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
          r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
_NOT_A_RESULT = re.compile(
    r"https?://\S+|[A-Z][A-Za-z]+/[0-9a-f-]{8,}|\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
    r"|\b\d{1,2}(?:st|nd|rd|th)?\s+" + _MONTH + r"\b\.?(?:,?\s+\d{4}\b)?|\b" + _MONTH + r"\.?\s+\d{1,2}\b(?:,?\s+\d{4}\b)?"
    r"|\b\d{1,2}:\d{2}(?:\s*[ap]\.?m\b)?|\b\d{1,2}\s*[ap]\.?m\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.#-])\d+(?:\.\d+)?(?![\w-]|\.\d)")
_BEFORE = re.compile(r"([A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*)?)[\s:=(]*$")
_LINK = {"at", "of", "is", "was", "reads", "read", "shows", "show", "equals", "and", "the", "a", "with", "value"}


def prompt_checks(rest: str) -> list[tuple[str, str]]:
    """[(id, text)] of the prompt's checks, up to its REPORT; a prompt with none is one check named ""."""
    marks = list(_CHECK.finditer(rest))
    if not marks:
        return [("", rest)]
    end = _CHECKS_END.search(rest, marks[-1].end())
    stops = [m.start() for m in marks[1:]] + [end.start() if end else len(rest)]
    return [(m.group(1), rest[m.end():stop]) for m, stop in zip(marks, stops)]


def own_patients(entries: list[dict]) -> dict:
    """{`Patient/<id>`: family name or ""} — the prompt's own patients: its `fact: Patient/<id>` entries."""
    out: dict = {}
    for e in entries:
        m = _FACT.match(e["values"][0]) if e["kind"] == "fact" else None
        if m and m.group("ref").startswith("Patient/"):
            out.setdefault(m.group("ref"), "")
            if (m.group("path") or "").endswith("family"):
                out[m.group("ref")] = m.group("value")
    return out


def check_patients(text: str, patients: dict) -> list[str]:
    """The patients a check is about: the one it names by family name, else every patient of the prompt."""
    named = [p for p, fam in patients.items() if fam and re.search(r"\b%s\b" % re.escape(fam), text)]
    return named or list(patients)


def pass_numbers(text: str) -> list[tuple[str, str]]:
    """[(number, the words before it)] of a check's PASS lines; dates, times, ids and codes are no result."""
    out = []
    for m in _PASS.finditer(text):
        body = _NOT_A_RESULT.sub(lambda x: "§" * len(x.group(0)), m.group("body"))
        for n in _NUMBER.finditer(body):
            before = body[:n.start()].replace('"', "")
            words = (_BEFORE.search(before).group(1).split() if _BEFORE.search(before) else [])
            while words and words[-1].lower() in _LINK:
                words.pop()
            out.append((n.group(0), words[-1] if words else ""))
    return out


def on_record(store, patient: str, name: str) -> str:
    """What the patient's own newest result of that name reads, as words for the refusal; "" when it cannot be said."""
    if store is None or len(alnum(name)) < 3:
        return ""
    try:
        b = store.get("Observation?subject=%s&_sort=-date&_count=300" % patient)
    except StoreError:
        return ""
    for res in (x.get("resource") or {} for x in (b or {}).get("entry", [])):
        got = _dotted(res, "valueQuantity.value")
        if got is not None and any(alnum(name) in alnum(n) for n in record_names(res)):
            return "%s's record reads %s %s (Observation/%s valueQuantity.value)" % (patient, record_names(res)[0], got,
                                                                                    res.get("id"))
    return "%s has no result named %s" % (patient, name)


def judge_numbers(rest: str, entries: list[dict], store) -> tuple[list[str], int]:
    """[T2-PROMPT-VALUES-1] (report lines, refusals): each PASS number is read from the prompt's own patient."""
    patients = own_patients(entries)
    vals = [m for e in entries if e["kind"] == "value" for m in [_VALUE.match(e["values"][0].replace('"', ""))] if m]
    counts = [(m.group("query"), m.group("n")) for e in entries if e["kind"] == "count"
              for m in [_COUNT.match(e["values"][0])] if m and m.group("op") == "=="]
    lines, bad, n, seen = [], 0, 0, set()
    for cid, text in prompt_checks(rest):
        own = check_patients(text, patients)
        for num, name in pass_numbers(text):
            if (cid, num, name) in seen:
                continue
            seen.add((cid, num, name))
            n += 1
            hit = [v for v in vals if same_number(v.group("n"), num)
                   and (not v.group("what") or not name or alnum(name) in alnum(v.group("what"))
                        or alnum(v.group("what")) in alnum(name))]
            if hit and store is not None:
                hit = [v for v in hit if _owned(store, v.group("ref"), own)]
            if hit or any(same_number(c, num) and any(p.split("/")[1] in q for p in own) for q, c in counts):
                continue
            bad += 1
            says = "; ".join(x for x in (on_record(store, p, name) for p in own) if x)
            lines.append("❌ number %s in check %s's PASS line (%s) — no `- value:` entry reads it from %s%s: add "
                         "`- value: %s %s = <Type>/<id> <path>` with what the record holds (%s)"
                         % (num, cid or "?", name or "no name before it", " / ".join(own) or
                            "the prompt's patient (no `fact: Patient/<id>` entry)", " — " + says if says else "",
                            name or "<name>", "<number>", VALUES_RULE))
    if n and not bad:
        lines.append("✅ numbers — %d in the PASS lines, each read from the prompt's own patient (%s)" % (n, VALUES_RULE))
    return lines, bad


def _owned(store, ref: str, patients: list[str]) -> bool:
    try:
        return owner_of(store.get(ref) or {}) in patients
    except StoreError:
        return True                                    # its own value entry is then "not judged"


# ── [T2-PROMPT-WALKED-1] the steps, and the walk that proves them ──────────────────────────────────────────────────
_VERB = re.compile(r"\b(press|click|tap|choose|select|pick|tick|untick)\b", re.IGNORECASE)
_TYPE = re.compile(r"\b(?:type|fill\s+in)\b(?!\s*=)", re.IGNORECASE)
_THEN = re.compile(r'\bthen\s+["“]([^"”\n]+)["”]', re.IGNORECASE)
_AND = re.compile(r'[^"“”.;\n]{0,80}?\band\s+["“]([^"”\n]+)["”]', re.IGNORECASE)
_SET = re.compile(r'["“]([^"”\n]+)["”]\s*=\s*\S')
_IF_AFTER = re.compile(r"[^.;)\n]{0,30}\bif (?:it|one|the app|the screen)\b", re.IGNORECASE)
_NOUNS = {"you", "i", "we", "to", "a", "an", "the", "this", "that", "each", "every", "last", "next", "first", "second",
          "of", "visit", "no", "any", "menu", "what", "which", "one", "other"}
_NEG = re.compile(r"\b(?:never|not|no|don't|without|cannot)\b|n't\b", re.IGNORECASE)
_IF = re.compile(r"\b(?:if|unless|when it|for each)\b", re.IGNORECASE)
_ADDRESS = re.compile(r"\s*(?:only\b|https?://|[\w.+-]+@[\w-]+\.)", re.IGNORECASE)


def _sentence(text: str, at: int) -> tuple[int, int]:
    """(start, end) of the sentence holding `at`: from the last . ; : ( or line break to the next . ; or line break."""
    cut = max([m.end() for m in re.finditer(r"[.;](?=\s)|\n", text[:at + 1]) if m.end() <= at] or [0])
    m = re.search(r"[.;](?=\s)|\n", text[at:])
    return cut, at + m.start() if m else len(text)


def _negated(text: str, at: int) -> bool:
    """`Never press …`, `do not press …`: no step. Only the words since the last comma, bracket or stop count."""
    return bool(_NEG.search(re.split(r"[.;:,(\n]", text[:at])[-1]))


def _phrase(text: str) -> str:
    words = re.split(r"[.;:,(\n]", text.strip(" :"))[0].split()
    return " ".join(words[:8]).strip("\"“” ")


def prompt_steps(rest: str) -> list[dict]:
    """Every step the prompt tells the agent to do on a screen: {"check", "kind" press | choose | type, "names" [the
    control's quoted name, or its alternatives; else the step's own words], "quoted", "if" (its sentence is conditional),
    "times" (how often the check asks for it, conditional ones aside)}. `"Mode" = "Once"` sets a box: a type step.
    Outside the checks (rules, sign-in) only quoted controls count; `Never press …` is no step."""
    out, seen = [], {}

    def add(cid, kind, names, quoted, cond):
        names = [n for n in (x.strip() for x in names) if n]
        key = (cid, tuple(sorted(choice_norm(n) for n in names)))
        if not names:
            return
        if key not in seen:
            seen[key] = {"check": cid, "kind": kind, "names": names, "quoted": quoted, "if": True, "times": 0}
            out.append(seen[key])
        if not cond:
            seen[key]["if"] = False
            seen[key]["times"] += 1

    checks = prompt_checks(rest)
    for cid, text in checks:
        bare = _FAIL.sub(lambda m: " " * len(m.group(0)),
                         _PASS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text))
        spans = []                                         # quoted controls already taken as a press
        found = []
        for start, end, groups in iter_choices(text):
            verb = _VERB.match(text, start)
            spans.append((start, end))
            if _negated(text, start):
                continue
            kind = "press" if verb and verb.group(1).lower() in ("press", "click", "tap") else "choose"
            cond = bool(_IF.search(text[_sentence(text, start)[0]:start]) or _IF_AFTER.match(text, end))
            more = []
            m = _AND.match(text, end)
            while m:
                more.append([m.group(1)])
                spans.append((end, m.end()))
                end = m.end()
                m = _AND.match(text, end)
            found += [(start, kind, g, True, cond) for g in groups + more]
        for m in _THEN.finditer(text):
            if not any(a <= m.start() < b for a, b in spans) and not _negated(text, m.start()):
                spans.append((m.start(), m.end()))
                found.append((m.start(), "press", [m.group(1)], True,
                              bool(_IF.search(text[_sentence(text, m.start())[0]:m.start()]))))
        for m in _SET.finditer(bare):
            found.append((m.start(), "type", [m.group(1)], True, False))
        for m in _VERB.finditer(bare):
            s0, s1 = _sentence(bare, m.start())
            before = re.findall(r"[\w']+", bare[s0:m.start()])
            if any(a <= m.start() < b for a, b in spans) or _negated(bare, m.start()) \
                    or (before and before[-1].lower() in _NOUNS):
                continue
            words = _phrase(bare[m.end():s1])
            if not words or words.split()[0].lower() in ("no", "only", "nothing") or _EMAIL.search(bare, s0, s1) \
                    or _SIGNIN.search(bare, s0, s1):       # the sign-in is judged by its own rule
                continue
            quoted = False
            if words.split()[0].lower() in ("it", "them", "both"):     # `… a button reads "X": press it`
                last = quoted_all(bare[s0:m.start()])
                words, quoted = (last[-1], True) if last else (words, False)
            found.append((m.start(), "press" if m.group(1).lower() in ("press", "click", "tap") else "choose", [words],
                          quoted, bool(_IF.search(bare[s0:m.start()]))))
        for m in _TYPE.finditer(bare):
            s0, s1 = _sentence(bare, m.start())
            before = re.findall(r"[\w']+", bare[s0:m.start()])
            if (before and before[-1].lower() in _NOUNS) or _negated(bare, m.start()) or _ADDRESS.match(bare, m.end()):
                continue
            free = [q for q in _QUOTED.finditer(bare, s0, m.start())
                    if not any(a <= q.start() < b for a, b in spans)]
            if free and any(a > free[-1].start() for a, b in spans if b <= m.start()):
                free = []                                  # `Go to "Home", press "Find patient" and type …`: no box named
            names = [q.group(1) or q.group(2) for q in free]
            if len(names) > 1 and not re.search(r"\bor\b|\bno such\b", bare[free[0].end():free[-1].start()]):
                names = names[-1:]
            words = _phrase(re.sub(r"^\s*(?:instead|exactly)\b", "", bare[m.end():s1]))
            cond = bool(_IF.search(bare[s0:(free[0].start() if free else m.start())]))
            if names or words:
                found.append((m.start(), "type", names or [words], bool(names), cond))
        for _, kind, names, quoted, cond in sorted(found, key=lambda f: f[0]):
            add(cid, kind, names, quoted, cond)
    return out


def step_key(cid: str, name: str) -> tuple:
    return (cid.upper(), choice_norm(name))


def step_words(st: dict) -> str:
    return "%s%s %s" % (st["check"] + " " if st["check"] else "", st["kind"],
                        " | ".join('"%s"' % n for n in st["names"]))


_WALKED = re.compile(r'^(?:(?P<check>[A-Z]\d{1,2})\s+)?(?:press|choose|type)\s+"', re.IGNORECASE)


def read_proof(entry: dict, base: Path) -> tuple[Optional[dict], str]:
    """(the walk's record, "") for a `walk-proof: <file> <sha256>` entry, or (None, why not)."""
    parts = entry["values"][0].split()
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[1]):
        return None, "is not `<file> <sha256>`"
    path = Path(parts[0]) if Path(parts[0]).is_absolute() else Path(base) / parts[0]
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError) as e:
        return None, "%s cannot be read (%s)" % (path.name, type(e).__name__)
    if hashlib.sha256(raw).hexdigest() != parts[1]:
        return None, "%s was changed after the walk (its sha256 differs)" % path.name
    if not isinstance(data, dict) or data.get("schema") != WALK_SCHEMA or not isinstance(data.get("steps"), list):
        return None, "%s is no record of scripts/t2_walk.py" % path.name
    return data, ""


def visit_facts(enc: dict) -> dict:
    """What a visit's screen depends on: its type and its booked reason."""
    types = enc.get("type") or []
    codes = sorted(c.get("code") for t in types for c in t.get("coding") or [] if c.get("code"))
    return {"visit": codes or sorted(t.get("text") or "" for t in types),
            "reason": sorted((r.get("text") or (r.get("coding") or [{}])[0].get("display") or "").strip()
                             for r in enc.get("reasonCode") or [])}


def owners_of(res: dict) -> list[str]:
    return [g.get("reference") or "" for g in res.get("generalPractitioner") or []]


def refused_owner(res: dict) -> str:
    """The refused account (Dr K's) a patient or visit names, or ""."""
    text = json.dumps(res)
    return next((r for r in REFUSED_OWNERS if "Practitioner/" + r in text), "")


def twin_problems(proof: dict, patients: dict, build: str, store) -> list[str]:
    """Why this walk proves nothing for the prompt: its build, its twin, whose twin, the twin's visit."""
    out = []
    got, twin, of = str(proof.get("build") or ""), proof.get("twin") or "", proof.get("twin_of") or ""
    if len(got) < 7 or not (got.startswith(build) or build.startswith(got)):
        out.append("it walked build %s, the prompt is for %s: an older-build proof" % (got[:12] or "?", build[:12]))
    if of not in patients:
        out.append("it is a twin of %s, no patient of this prompt" % (of or "nobody"))
    if not re.fullmatch(r"Patient/[\w-]+", twin) or twin in patients:
        out.append("it was walked on %s, which is no twin" % (twin or "nobody"))
    if out or store is None:
        return out
    a, b = store.get(of), store.get(twin)
    if not a or not b:
        return ["%s is not in the store" % (of if not a else twin)]
    if refused_owner(b):
        out.append("%s is a patient of Practitioner/%s — never a twin" % (twin, refused_owner(b)))
    if owners_of(a) != owners_of(b):
        out.append("%s has another provider (%s) than %s" % (twin, ", ".join(owners_of(b)) or "none", of))
    ea, eb = (store.get(proof.get(k) or "Encounter/-") for k in ("encounter_of", "encounter"))
    if not ea or not eb or owner_of(ea) != of or owner_of(eb) != twin:
        out.append("its visits (%s, %s) are not those of %s and its twin" % (proof.get("encounter_of"),
                                                                             proof.get("encounter"), of))
    elif visit_facts(ea) != visit_facts(eb):
        out.append("the twin's visit is %s, the prompt's is %s" % (visit_facts(eb), visit_facts(ea)))
    return out


def booked_reason(entries: list[dict], store) -> str:
    """The booked reason of the prompt's visit(s), as words for a refusal; "" when none can be read."""
    out = []
    for e in entries if store is not None else []:
        m = _FACT.match(e["values"][0]) if e["kind"] == "fact" else None
        if m and m.group("ref").startswith("Encounter/"):
            try:
                why = visit_facts(store.get(m.group("ref")) or {})["reason"]
            except StoreError:
                continue
            out += ['%s has the booked reason "%s"' % (m.group("ref"), r) for r in why if r]
    return "; ".join(dict.fromkeys(out))


def judge_walk(rest: str, entries: list[dict], store, walk: dict) -> tuple[list[str], int, int]:
    """[T2-PROMPT-WALKED-1] (report lines, refusals, not judged): each step was found by a walk of this build on a twin."""
    steps = prompt_steps(rest)
    if not steps:
        return ["· no press, choose or type step in the prompt — nothing to walk"], 0, 0
    patients, lines, bad, unjudged = own_patients(entries), [], 0, 0
    proofs = []
    named = [e for e in entries if e["kind"] == WALK_PROOF]
    if not named:
        lines.append("❌ no walk — run scripts/t2_walk.py on a twin of the prompt's patient; it writes the `- walk-proof:` "
                     "and `- walked:` lines (%s)" % WALK_RULE)
        bad += 1
    for e in named:
        proof, why = read_proof(e, walk["base"])
        try:
            whys = [why] if proof is None else twin_problems(proof, patients, walk["build"], store)
        except StoreError as err:
            unjudged += 1
            lines.append("? walk-proof %s — %s" % (e["values"][0].split()[0], err))
            continue
        if whys:
            bad += 1
            lines.append("❌ walk-proof %s — %s (%s)" % (e["values"][0].split()[0], "; ".join(whys), WALK_RULE))
            continue
        if store is None:
            unjudged += 1
            lines.append("? walk-proof %s — no store (--no-store): the twin cannot be compared" % e["values"][0].split()[0])
        proofs.append(proof)
        lines.append("✅ walk-proof %s — build %s, twin %s of %s" % (e["values"][0].split()[0], str(proof["build"])[:12],
                                                                    proof["twin"], proof["twin_of"]))
    said = set()
    for e in entries:
        m = _WALKED.match(e["rest"]) if e["kind"] == WALKED else None
        if m:
            said.add(step_key(m.group("check") or "", e["values"][0]))
    texts, reason, missing = dict(prompt_checks(rest)), None, 0
    for st in steps:
        own = check_patients(texts.get(st["check"], ""), patients)
        recs = [r for p in proofs if p["twin_of"] in own for r in p["steps"]
                if any(step_key(r.get("check") or "", r.get("name") or "") == step_key(st["check"], n)
                       for n in st["names"])]
        good = [r for r in recs if r.get("found") is True or (st["if"] and r.get("not_shown") is True)]
        told = any(step_key(r.get("check") or "", r["name"]) in said for r in good)
        if told and len(good) >= st["times"]:
            continue
        missing += 1
        if told:
            why = "the check asks for it %d times, the walk did it %d" % (st["times"], len(good))
        elif good:
            why = "the walk found it but no `- walked:` line says so"
        elif recs:
            like = {w for n in st["names"] for w in re.findall(r"[a-z]{4,}", n.lower())}
            offers = sorted((str(x) for x in recs[-1].get("seen") or []),
                            key=lambda x: not like & set(re.findall(r"[a-z]{4,}", x.lower())))     # the likeliest first
            why = "the walk did NOT find it at %s: %s%s" % (
                recs[-1].get("path") or "?", recs[-1].get("why") or "not on the screen",
                "; the screen offers %s" % ", ".join('"%s"' % x for x in offers[:12]) if offers else "")
        else:
            why = "not walked"
        if st["kind"] == "type" and re.search(r"\bvisit\b", texts.get(st["check"], ""), re.IGNORECASE):
            reason = booked_reason(entries, store) if reason is None else reason
            why += " — %s, and a visit's boxes differ with it" % reason if reason else ""
        lines.append("❌ step %s — %s (T2-PROMPT-WALKED-1)" % (step_words(st), why))
    bad += missing
    if not missing and not bad:
        lines.append("✅ steps — %d, each found on its screen by the walk (%s)" % (len(steps), WALK_RULE))
    return lines, bad, unjudged


def check(text: str, source: Optional[Source], store, driver: Optional[Driver] = None,
          stamp: Optional[dict] = None, login_rule: bool = True, values_rule: bool = False,
          walk: Optional[dict] = None, ways_rule: bool = False) -> tuple[int, list[str]]:
    """(exit code, report lines). `store` None ⇒ store entries are not judged (exit 2 if any). `driver` None ⇒ the
    choices are not judged ([T2-PROMPT-CHOICES-1]: main always passes the T1 driver, unless T2_PROMPT_CHOICES=off).
    `stamp` None ⇒ the build stamp is not judged; {"served": <sha or None>} ⇒ judged ([T2-PROMPT-BUILD-STAMP-1]).
    `values_rule` ⇒ every PASS number needs its value line ([T2-PROMPT-VALUES-1]); `walk` {"build": <sha>, "base": <the
    prompt's folder>} ⇒ every step needs its walked line ([T2-PROMPT-WALKED-1]) — main always passes both, unless off."""
    section, rest = split_prompt(text)
    if section is None:
        return EXIT_NOT_JUDGED, ["✗ no `## BUILD CHECK` section — nothing can be checked; NOT ready (%s)" % RULING]
    entries, problems = parse_entries(section)
    lines = ["✗ %s" % p for p in problems]
    bad, unjudged = len(problems), 0
    if not entries:
        lines.append("✗ the BUILD CHECK section has no entries")
        bad += 1
    patients = own_patients(entries)
    for e in entries:
        kind = e["kind"]
        if kind == "typed":
            lines.append("· typed %s — words the agent types; nothing to find" % e["values"][0][:60])
            continue
        if kind in (WAIVER, STAMP, WALKED, WALK_PROOF, AGREED):
            continue                                   # judged with the choices / the stamp / the walk / the ways
        if kind in SOURCE_KINDS:
            if source is None:
                unjudged += 1
                lines.append("? %s %s — no build source" % (kind, e["values"]))
                continue
            try:
                found = next(((v, w) for v in e["values"] for w in [find_in_source(source, v)] if w), None)
            except SourceError as err:
                unjudged += 1
                lines.append("? %s %s — the build source cannot be read: %s" % (kind, " | ".join(map(repr, e["values"])), err))
                continue
            if found:
                lines.append("✅ %s %r — %s" % (kind, found[0], found[1]))
            else:
                bad += 1
                lines.append("❌ %s %s — not in the build source at %s" % (kind, " | ".join(map(repr, e["values"])),
                                                                          source.ref[:12]))
            continue
        if store is None:
            unjudged += 1
            lines.append("? %s %s — no store (--no-store)" % (kind, e["values"][0]))
            continue
        try:
            ok, why = judge_store(e, store, source, list(patients))
        except StoreError as err:
            unjudged += 1
            lines.append("? %s %s — %s" % (kind, e["values"][0], err))
            continue
        bad += 0 if ok else 1
        lines.append("%s %s %s — %s" % ("✅" if ok else "❌", kind, e["values"][0], why))
    # a value or walked line proves a number or a step, never a label: it covers nothing here
    for u in uncovered(rest, [e for e in entries if e["kind"] not in ("value", WALKED, WALK_PROOF, AGREED)]):
        bad += 1
        lines.append("❌ named in the prompt, no BUILD CHECK entry covers it: %s" % u)
    if login_rule:                                     # [T2-PROMPT-LOGIN-EMAIL-1]
        more, refused = judge_signin(rest, entries)
        lines += more
        bad += refused
    if driver is not None:                             # [T2-PROMPT-CHOICES-1]
        more, refused = judge_choices(rest, entries, driver)
        lines += more
        bad += refused
    if stamp is not None:                              # [T2-PROMPT-BUILD-STAMP-1]
        more, refused, nj = judge_stamp(rest, entries, stamp.get("served"))
        lines += more
        bad += refused
        unjudged += nj
    if values_rule:                                    # [T2-PROMPT-VALUES-1]
        more, refused = judge_numbers(rest, entries, store)
        lines += more
        bad += refused
    if walk is not None:                               # [T2-PROMPT-WALKED-1]
        more, refused, nj = judge_walk(rest, entries, store, walk)
        lines += more
        bad += refused
        unjudged += nj
    if ways_rule:                                      # [T2-PROMPT-WAYS-1]
        more, refused, nj = judge_ways(rest, entries, store)
        lines += more
        bad += refused
        unjudged += nj
    if bad:
        code = EXIT_NOT_READY
        lines.append("NOT READY — %d missing or uncovered; do not say ready (%s)" % (bad, RULING))
    elif unjudged:
        code = EXIT_NOT_JUDGED
        lines.append("NOT JUDGED — %d entr%s could not be checked; do not say ready" % (unjudged,
                                                                                       "y" if unjudged == 1 else "ies"))
    else:
        code = EXIT_READY
        lines.append("READY — every named thing is in the build and %s (%d entries)"
                     % (getattr(store, "label", "the dev store"), len(entries)))
    return code, lines


def _clinical_dir() -> Optional[Path]:
    try:
        repos = (yaml.safe_load(REPOS_CONFIG.read_text(encoding="utf-8")) or {}).get("repos") or {}
        d = (repos.get("clinical-mp") or {}).get("project_dir")
        return Path(d) if d else None
    except Exception:
        return None


def build_sha(app: str, opener: Callable = urllib.request.urlopen) -> Optional[str]:
    try:
        with opener(app.rstrip("/") + "/build-info.json", timeout=10) as r:
            sha = json.load(r).get("sha")
        return sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{7,40}", sha) else None
    except Exception:
        return None


def main(argv: Optional[list] = None, store_factory: Optional[Callable] = None,
         opener: Callable = urllib.request.urlopen, pilot_factory: Optional[Callable] = None) -> int:
    ap = argparse.ArgumentParser(prog="t2_prompt_check.py", description="exit 0 only when a T2 prompt's named "
                                 "things are all in the build and the dev store")
    ap.add_argument("prompt")
    ap.add_argument("--source")
    ap.add_argument("--ref")
    ap.add_argument("--app", default=DEFAULT_APP)
    ap.add_argument("--store", help="default %s; the pilot's own for --app %s" % (DEFAULT_STORE, PILOT_APP))
    ap.add_argument("--env-file")
    ap.add_argument("--project", help="default the dev project (the pilot's for --app %s)" % PILOT_APP)
    ap.add_argument("--no-store", action="store_true")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_NOT_JUDGED
    try:
        text = Path(a.prompt).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print("✗ cannot read %s (%s) — NOT JUDGED" % (a.prompt, e))
        return EXIT_NOT_JUDGED
    src_dir = Path(a.source) if a.source else _clinical_dir()
    ref = a.ref or build_sha(a.app, opener)
    head = []
    if src_dir is None or ref is None:
        print("✗ no build source (%s) or no build ref (%s/build-info.json unreadable; pass --ref) — NOT JUDGED"
              % (src_dir, a.app))
        return EXIT_NOT_JUDGED
    source = Source(src_dir, ref)
    why = source.usable()
    if why:
        print("✗ %s — NOT JUDGED" % why)
        return EXIT_NOT_JUDGED
    head.append("build source %s at %s%s" % (src_dir, ref[:12], "" if a.ref else " (the sha %s serves)" % a.app))
    driver = None                                       # [T2-PROMPT-CHOICES-1]
    if "".join(os.environ.get(CHOICES_VAR, "").split()).lower() == "off":
        head.append("· choices not judged (%s=off)" % CHOICES_VAR)
    else:
        driver, why = driver_choices(DRIVER_PY, DRIVER_MJS)
        if driver is None:
            print("✗ %s — the choices cannot be judged; NOT JUDGED (%s=off skips them)" % (why, CHOICES_VAR))
            return EXIT_NOT_JUDGED
        head.append("T1 driver choices: %d (%s / %s)" % (len(driver.choices), DRIVER_PY.name, DRIVER_MJS.name))
    login_rule = "".join(os.environ.get(LOGIN_VAR, "").split()).lower() != "off"   # [T2-PROMPT-LOGIN-EMAIL-1]
    if not login_rule:
        head.append("· sign-in login email not judged (%s=off)" % LOGIN_VAR)
    stamp = None                                        # [T2-PROMPT-BUILD-STAMP-1]
    if "".join(os.environ.get(STAMP_VAR, "").split()).lower() == "off":
        head.append("· build stamp not judged (%s=off)" % STAMP_VAR)
    elif a.ref:
        head.append("· build stamp not judged (--ref given: no served build to compare)")
    else:
        stamp = {"served": ref}
    values_rule = "".join(os.environ.get(VALUES_VAR, "").split()).lower() != "off"    # [T2-PROMPT-VALUES-1]
    if not values_rule:
        head.append("· the numbers in PASS lines not judged (%s=off)" % VALUES_VAR)
    walk = {"build": ref, "base": Path(a.prompt).resolve().parent}                    # [T2-PROMPT-WALKED-1]
    if "".join(os.environ.get(WALK_VAR, "").split()).lower() == "off":
        walk = None
        head.append("· the walk of the steps not judged (%s=off)" % WALK_VAR)
    ways_rule = "".join(os.environ.get(WAYS_VAR, "").split()).lower() != "off"        # [T2-PROMPT-WAYS-1]
    if not ways_rule:
        head.append("· the agreed list, the ways and the sends not judged (%s=off)" % WAYS_VAR)
    store = None
    pilot = a.app.rstrip("/") == PILOT_APP and not a.store and not a.project          # [T2-PROMPT-PILOT-STORE-1]
    a.store, a.project = a.store or DEFAULT_STORE, a.project or DEV_PROJECT
    if pilot and not a.no_store:
        try:
            store = (pilot_factory or PilotStore)()
            proj = store.project()
        except (StoreError, ImportError) as e:
            print("✗ the pilot store cannot be read: %s — NOT JUDGED" % e)
            return EXIT_NOT_JUDGED
        if not proj or proj != store.want_project:
            print("✗ the pilot client is in project %s, not the pilot's %s — refused, nothing read — NOT JUDGED"
                  % (proj, store.want_project))
            return EXIT_NOT_JUDGED
        head.append("pilot store, project %s (GET only, through pilot_t1's client)" % proj)
    elif not a.no_store:
        env = env_values(Path(a.env_file) if a.env_file else src_dir / ".env",
                         ("MEDPLUM_CLIENT_ID", "MEDPLUM_CLIENT_SECRET"))
        store = (store_factory or Store)(a.store, env.get("MEDPLUM_CLIENT_ID", ""),
                                         env.get("MEDPLUM_CLIENT_SECRET", ""))
        try:
            proj = store.project()
        except StoreError as e:
            print("✗ the store at %s cannot be read: %s — NOT JUDGED" % (a.store, e))
            return EXIT_NOT_JUDGED
        if proj != a.project:
            print("✗ the store login is in project %s, not the dev project %s — refused, nothing read (never the "
                  "pilot's or Dr K's) — NOT JUDGED" % (proj, a.project))
            return EXIT_NOT_JUDGED
        head.append("dev store %s, project %s (GET only)" % (a.store, proj))
    code, lines = check(text, source, store, driver, stamp, login_rule, values_rule, walk, ways_rule)
    if a.json:
        print(json.dumps({"exit": code, "context": head, "lines": lines}, indent=2, ensure_ascii=False))
    else:
        for line in head + lines:
            print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
