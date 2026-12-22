# T2 — synthetic-provider session on :3004 (build 507b5bbc), 2026-12-22 about 16:00 ET

Prepared S7-CORE-93 (Gemma). One synthetic patient of Dr. Maya Chen-Park; no patient of Dr K, not the pilot.

## A · Before the run — read back by id
1. :3004 serves 507b5bbc. T1 part A done on two twin patients (Thorburn).
2. Nils Birkeland, Patient/abfdd5da-ab36-434d-828f-74501aae2e04, Longevity member. Review Encounter/05ea2bbd-e28a-4329-b0f6-11f11f432d98 planned, today 4:30 PM; baseline results waiting, none released. One synthetic RDW result added so the biological age can be computed.
3. Left out because T1 found them broken: "Release to member" on the panel rows (CBC, CMP) and the "prev visit" button. Not exercisable: pre-visit "Send to portal" (no rule screen).

**George: copy ONLY the block between the two ===== lines into the Edge agent.**

=====

I am Dr. Maya Chen-Park, a physician in a concierge Longevity practice, on our clinic app at http://localhost:3004 — synthetic test patients only, nothing real. This afternoon: find my patients, set one device reminder for a moment and take it back, share two lab results with a member, run his Longevity review visit and sign it, and send him the summary. Work through it as me: I tell you what I want done. Find your way with the app's own menus, tabs and buttons, and tell me what you see at each check below.

MY PATIENT
Nils Birkeland, 64, man, a Longevity member. His Longevity review is booked today at 4:30 PM and his baseline results are waiting. He takes rosuvastatin, plus fish oil and aspirin that he buys himself. None of the waiting results has been shared with him.

WHAT I WANT DONE: checks A1 to A7, in that order.

RULES
- Step 0 first: in THIS tab's address bar type http://localhost:3004/build-info.json and read the sha. It must start with 507b5bb. If it does not, stop everything and report FAIL with the sha you see.
- Stay in this one tab for the whole run; leave the browser's tab and window controls alone. If a screen stops responding, wait 30 seconds once; if it still does not respond, mark that check FAIL and go on.
- Sign in yourself at http://localhost:3004/signin. Click the email box and TYPE sit-chen-park@spectricom.local, then press the page's Continue / Sign in buttons as it asks; the browser fills the password. Never type or read out a password. If the password does not fill, stop and tell me. If the app opens already signed in as someone else, sign out from the "Profile menu" (top right) first, then sign in as above. That is the only sign-out allowed. Never open localhost:3002, localhost:3006 or localhost:3000.
- After signing in, use only the app's own menus, tabs and buttons. Only http:// addresses, never https://. Type an address only for step 0 and the sign-in page; if a menu click fails twice, say so and mark the check FAIL.
- Open no other patient's chart. Other names appear in lists; ignore them, including other patients with similar surnames.
- Type only the words given in the checks below, exactly, plus the sign-in email and the search words. If the app needs other words or a choice I have not given, stop that check, mark it BLOCKED, say what it asked, and go on.
- Never press "Sign anyway" or "Continue without codes". Never use an AI draft button or "Regenerate". Prescribe nothing. Order nothing. Book nothing. Save no cohort. Record no vitals.
- No downloads. Send nothing to the patient other than what a release sends by itself.
- Pop-up messages disappear quickly: read and quote them as soon as you press.
- For each check reply PASS*, FAIL, BLOCKED or NOT EXERCISED. Quote what the screen shows and copy the address bar. PASS* is provisional until I read the saved record back. If a later check needs one that failed, mark the later one BLOCKED (name the check). Never work around a failure.
- Separators, capitals and anything shown as … may differ from the screen; the words must match.

CHECKS

C0. The build. PASS*: build-info.json shows a sha starting 507b5bb (quote it). Any other sha: FAIL, stop.

C1. Signed in as me. PASS*: Home greets Dr. Chen-Park (quote the greeting and the date line).

A1. Find my patients.
  (a) Open "Patients" and choose "All in my practice". Quote the line that says how many have no practice on file and the "Showing …" line. In "Filter patients by name" type Birkeland.
  (b) Go to "Home", press "Find patient" and type SITHarness. Quote one result line, then close the search with Escape. Open none of them.
  (c) On Home open "Patient cohorts", press "New cohort". Leave "Add criterion" on "Active condition", in "Code" type E78.00, press "Add", then "Preview matches". Quote the "matching patients" line. Do not save.
PASS*: (a) lists Nils Birkeland; (b) results read "No practice on file"; (c) the matches include Nils Birkeland.

A2. A device reminder, set and taken back. THIS SETTING COVERS THE WHOLE PRACTICE: once you have saved it you must clear it before you do anything else, even if a step fails.
  (a) Open "Admin", then "Clinical Configuration", then the "Cadence" tab. Under "Set a cadence": "Row" = Continuous glucose monitor (CGM) in non-diabetics; "Scope" stays "Practice"; "Mode" = "Once". In "Label" type CGM wear. In "Citation" type Practice protocol, synthetic rehearsal. Press "Save cadence". Quote the new row under "Cadences set here".
  (b) Find Nils Birkeland, open today's Longevity review (its "Pre-visit" page; do NOT press "Start visit" yet) and open "Longevity items due". Quote the line that names CGM. The line under "Before this visit" saying no pre-visit questionnaire rules are set is expected.
  (c) Go back to "Admin", "Clinical Configuration", "Cadence". In the CGM row press "Clear", then press it again when it reads "Click again to clear". Quote what "Cadences set here" says now.
PASS*: the CGM line appears as due in (b) and in (c) the page says "No cadence is set at practice or provider scope". If (c) fails, say so at the TOP of your report under Left set.

A3. Share two results, one at a time. Open Nils Birkeland's chart, tab "Labs & imaging". On the row ApoB press "Release to member" and quote the message. On the row hs-CRP press "Release to member" and quote the message. Press NO other release button — above all not on the rows "CBC with Differential" or "Comprehensive Metabolic Panel". Then press "Preview portal" and read "Health Snapshot" and "Lab Results". Then press "Back to chart".
PASS*: under "Longevity lab results" the preview shows ApoB at 131 and hs-CRP at 3.28, and no other value from the 26 November draw (such as fasting glucose or ferritin) appears under it; no "Biological age" card. (Older November 24 results under "Lab Results" are ordinary results and are expected.) Quote both cards.

A4. The biological age cannot go out early. On the chart's first page, in the "Biological Age" card, press "Release to member" once and at once quote the message.
PASS*: a message begins "Release refused" and names the results not yet released, and the card still reads "Not released". FAIL: the estimate reads released, or nothing is said. Do not release the results it names.

A5. The review visit: write and sign.
  - Open today's Longevity review and press "Start visit".
  - In the row "History of present illness" type: Review of baseline results. Taking rosuvastatin without muscle aches.
  - In the "General plan" box type: Continue rosuvastatin at the current dose. Repeat ApoB and lipid panel in 3 months.
  - In the medication reconciliation choose "Continue" for rosuvastatin and "Keep" for both patient-reported items (fish oil, aspirin), then press "Complete reconciliation".
  - Do not press the "prev visit" buttons. Add no problem and no order.
  - Press "Review and finalize". Leave "Schedule follow-up" unticked and the billing code empty. Press "Sign and submit". If it asks you to tick a box about flags or AI content, quote it and tick it.
PASS*: the visit reads signed by Dr. Maya Chen-Park with a time (quote the line). I wrote only a general plan, so a line saying problems were not addressed is expected. FAIL: "Sign and submit" stays grey (quote what it lists), or your words are missing from the signed note.

A6. Send him the summary. First go to "Home" and quote the "Next steps" entry dated today for Nils Birkeland ("Release the visit summary to the portal"). An entry for him dated November 24 is older and expected. Then open today's signed visit again, press "Release summary", then "Release to patient", and quote the confirmation. Press "Preview portal" and read "Visit Summaries".
PASS*: the message says the summary was released and the preview lists a visit summary dated today by Dr. Maya Chen-Park. Then press "Back to chart".

A7. The same signed note everywhere.
  (a) "Home": the entry for him dated today is gone from "Next steps".
  (b) His chart, first page, "Chart Timeline": today's visit reads "Signed".
  (c) His chart, "Problems": quote the three active problems.
PASS*: all three agree with the visit you signed: today's next step done, today's visit signed, and the same three problems still active.

REPORT (post it in the chat at the end, one line per check, in this order):
`C0 | PASS*/FAIL/BLOCKED/NOT EXERCISED | evidence: quote + address bar`
then `C1`, `A1` to `A7`.
Then: Left set (the CGM cadence still on) — or no; Unsafe (wrong clinician or patient; anything ordered; anything released beyond A3 and A6) — or none; Deviations (every wait, second click, typed address, sign-out, uncertain choice) — or none; Top 3 problems a physician would hit; Overall 1–10.

=====

## BUILD CHECK
- build: 507b5bbcdcc1654c6cf7e633700be349efde6dc0
- login: sit-chen-park@spectricom.local
- fact: Patient/abfdd5da-ab36-434d-828f-74501aae2e04 name.0.family = "Birkeland"
- fact: Encounter/05ea2bbd-e28a-4329-b0f6-11f11f432d98 status = "planned"
- label: "Patients"
- label: "All in my practice"
- label: "no practice on file"
- label: "Showing"
- label: "Filter patients by name"
- label: "Home"
- label: "Find patient"
- label: "No practice on file"
- label: "Patient cohorts"
- label: "New cohort"
- label: "Add criterion"
- label: "Active condition"
- label: "Code"
- label: "Add"
- label: "Preview matches"
- label: "matching patient"
- label: "Admin"
- label: "Clinical Configuration"
- label: "Cadence"
- label: "Set a cadence"
- label: "Row"
- label: "Scope"
- label: "Practice"
- label: "Mode"
- label: "Once"
- label: "Label"
- label: "Citation"
- label: "Save cadence"
- label: "Cadences set here"
- label: "Clear"
- label: "Click again to clear"
- label: "No cadence is set at practice or provider scope"
- label: "Pre-visit"
- label: "Longevity items due"
- label: "Before this visit"
- label: "Start visit"
- label: "Labs & imaging"
- label: "Release to member"
- label: "CBC with Differential"
- label: "Comprehensive Metabolic Panel"
- label: "Preview portal"
- label: "Back to chart"
- label: "Health Snapshot"
- label: "Lab Results"
- label: "Longevity lab results"
- label: "Biological age"
- label: "Biological Age"
- label: "Release refused"
- label: "Not released"
- label: "History of present illness"
- label: "General plan"
- label: "Continue"
- label: "Keep"
- label: "Complete reconciliation"
- label: "Review and finalize"
- label: "Schedule follow-up"
- label: "Sign and submit"
- label: "Next steps"
- label: "Release the visit summary to the portal"
- label: "Release summary"
- label: "Release to patient"
- label: "Send to portal"
- label: "Visit Summaries"
- label: "Chart Timeline"
- label: "Signed"
- label: "Problems"
- label: "Profile menu"
- label: "Sign anyway"
- label: "Continue without codes"
- label: "Regenerate"
- typed: "Birkeland"
- typed: "SITHarness"
- typed: "CGM wear"
- typed: "Practice protocol, synthetic rehearsal"
- typed: "Review of baseline results. Taking rosuvastatin without muscle aches."
- typed: "Continue rosuvastatin at the current dose. Repeat ApoB and lipid panel in 3 months."
- driver-waiver: "Sign anyway" — named only as never to press
- driver-waiver: "Continue without codes" — named only as never to press
- driver-waiver: "All in my practice" — practice list under test, T1 drove it
- driver-waiver: "Find patient" — patient search under test, T1 drove it
- driver-waiver: "New cohort" — cohort preview under test
- driver-waiver: "Add" — adds the one cohort criterion
- driver-waiver: "Preview matches" — cohort preview, never saved
- driver-waiver: "Save cadence" — device cadence under test
- driver-waiver: "Clear" — takes the cadence back
- driver-waiver: "Click again to clear" — second press the button asks
- driver-waiver: "Release to member" — single result and estimate release under test
- driver-waiver: "Preview portal" — member view under test
- driver-waiver: "Back to chart" — leaves the preview
- driver-waiver: "Continue" — keeps rosuvastatin in reconciliation
- driver-waiver: "prev visit" — named only as never to press
- driver-waiver: "Release to patient" — visit summary release under test
- driver-waiver: "Enrol" — he is already enrolled, Finalize asked nothing in T1
