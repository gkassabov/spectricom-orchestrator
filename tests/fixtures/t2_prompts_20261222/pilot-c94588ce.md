# T2 — synthetic-provider rehearsal on the pilot (:3006, build c94588ce), 2026-12-22 12:00 ET, before Dr K's 14:00 test

Prepared S7-CORE-93 (Gemma). Two synthetic patients of Dr. Elena Marsh; no patient of Dr K is touched.

## A · Before the run (Gemma) — read back by id
1. Pilot :3006 serves c94588ce. FREEZE-PILOT left as is. No patient of Dr K written.
2. A: Glen Calder, Patient/c0d3dd09-08a6-4571-ae9f-ffa77ccca307, GP Dr. Elena Marsh. Encounter/1159d232-f2f4-4467-86cc-3f9058c018c1 planned, today 12:00, transcript loaded (DocumentReference/a8d92ac8-ccdd-421e-a373-1676288ea7e9). Lisinopril 10 mg still active. NOT drafted: the agent drafts it in A1.
3. B: Walter Brennan, Patient/eb345032-29c4-485c-bafe-ad8ee7a1ff23, same GP. Review Encounter/1a42637c-6ccd-48b9-bdc3-6d1ffe25683e planned, today 1:30 PM; 9 reports final, none released, no hold.
4. Why A is not a ready-made resumed visit: Dale Ashby's visit was signed on 12-18, and a route was gating all morning, so the twin journey could not run.

**George: copy ONLY the block between the two ===== lines into the Edge agent.**

=====

I am Dr. Elena Marsh, a physician in a concierge Longevity practice, on our clinic app at http://localhost:3006 — synthetic test patients only, nothing real. This afternoon I have two things: finish a consultation I already started, and run a review visit where lab results are waiting. Work through it as me: I tell you what I want done, not where to click. Find your way with the app's own menus, tabs and buttons, and tell me what you see at each check below.

MY TWO PATIENTS (no one else)
A. Glen Calder, 52, man. High blood pressure and prediabetes; his father had a heart attack at 58. He is here today at 12:00 for his Longevity initial consultation, roomed (BP 142/90), our conversation already in the visit's scribe notes. We agreed: he joins the Longevity programme today; he stops lisinopril (dry cough); he keeps his fish oil and vitamin D3. After the recording, looking at the screen together: his cholesterol goes on the problem list today; sleep apnea and weight we did not decide.
B. Walter Brennan, 64, man, a Longevity member. His Longevity review is booked today at 1:30 PM and his baseline results are waiting. He stopped atorvastatin for muscle aches months ago; at the first visit I started rosuvastatin. None of the waiting results has been released to him.

WHAT I WANT DONE: checks A1–A5 for Glen Calder first, then B1–B3 for Walter Brennan.

RULES
- Step 0 first: in THIS tab's address bar type http://localhost:3006/build-info.json and read the sha. It must start with c94588c. If it does not, stop everything and report FAIL with the sha you see.
- Stay in this one tab for the whole run; leave the browser's tab and window controls alone. If a screen stops responding, wait 30 seconds once; if it still does not respond, mark that check FAIL and go on.
- Sign in yourself at http://localhost:3006/signin. Click the email box and TYPE marsh-pilot@spectricom.local, then press the page's Continue / Sign in buttons as it asks; the browser fills the password. Never type or read out a password. If the password does not fill, stop and tell me. If the app opens already signed in as someone else, sign out from the profile menu (top right) first, then sign in as above. That is the only sign-out allowed. Never open localhost:3002, localhost:3004 or localhost:3000.
- After signing in, use only the app's own menus, tabs and buttons. Only http:// addresses, never https://. Type an address only for step 0 and the sign-in page; if a menu click fails twice, say so and mark the check FAIL.
- Work only on Glen Calder and Walter Brennan. Ignore every other patient, task and message, even one with a similar last name.
- Type only the words given in the checks below, exactly, plus the sign-in email and patient names in search boxes. If the app needs other words or a choice I have not given, stop that check, mark it BLOCKED, say what it asked, and go on.
- Never press "Sign anyway" or "Continue without codes". Prescribe nothing. Order nothing beyond the baseline plan in A5. If the app offers to record an intolerance for lisinopril, leave it and quote the offer. If the app offers anything else (a medicine, a refill, a substitute, a test), leave it and quote the offer.
- No downloads. Send no message to a patient other than what a release sends by itself.
- For each check reply PASS*, FAIL, BLOCKED or NOT EXERCISED. Quote what the screen shows, give the resource id the screen or address bar shows, and copy the address bar. PASS* is provisional until I read the saved record back. A click with no on-screen confirmation (a banner, a status change, or a signed, released or assigned line) is FAIL. A warning that does not stop you is a Note: quote it in full and carry on. If a later check needs one that failed, mark the later one BLOCKED (name the check). Never work around a failure.
- Separators, capitals and anything shown as … may differ from the screen; the words must match.

CHECKS

C0. The build. PASS*: build-info.json shows a sha starting c94588c (quote it). Any other sha: FAIL, stop.

C1. Signed in as me. PASS*: Home greets Dr. Marsh (quote the greeting and the date line).

A1. Draft Glen's note and stop before signing. Find Glen Calder with the app's patient search, open today's Longevity initial consultation and press "Start visit". Open "SCRIBE NOTES" (our conversation is there; change nothing), press "Draft whole note from visit notes" and wait until it has finished. Then answer the proposed problems on the visit page: for the cholesterol one (hyperlipidemia) press "Add" and pick the first diagnosis it offers from the visit notes; for EVERY other proposed problem press "Dismiss", type this as the reason:
Discussed in the visit; next steps to decide with the patient at the plan review
and press "Confirm dismiss". In the medication reconciliation choose Discontinue for lisinopril and Continue for every other medicine, then "Complete reconciliation", then "Review and finalize". Do NOT sign. PASS*: the finalize page shows Glen, unsigned, with AI lines still open (quote the proposals you saw and what you did with each, and the Encounter id). If no cholesterol problem is proposed, quote what is and carry on.

A2. Leave and resume. Go Home with the app's menu. Then find Glen again, open the in-progress visit and its review-and-finalize page ("Review and finalize"). At the bottom a button reads like "… AI lines still need Confirm or Remove · Review the AI lines": press it. PASS*: you land on the visit note with an open AI line in view (quote the button before you press and the line you landed on), and your proposal answers and medicine decisions are as you left them. FAIL: the page does not move, lands where no open line is in view, or something you did is gone.

A3. Answer every open AI line. They say "Please confirm". First quote every open line with its group heading and the buttons it offers. Then:
  (a) Under "From an earlier draft" (lines of the proposals I dismissed): press "Dismiss", then "Dismiss" again to keep the reason already in the box. If one of these offers "Agreed with the patient", quote it and still dismiss.
  (b) The FIRST line under a current heading (cholesterol first, if it has one) that offers "Agreed with the patient": press it, press "Use these words", then "Confirm agreed".
  (c) The SECOND such line: press "Edit", replace the words with
Talk about cholesterol treatment at the plan review
and press "Save". If that line is not about cholesterol, type instead: To be decided at the plan review
  (d) Every other open line: if it offers "Confirm" and says what we agreed above, press "Confirm". Otherwise press "Remove" (quote it); if it has no "Remove", press "Dismiss" twice as in (a).
PASS*: no line is left open and the agreed line reads "Agreed with the patient" (quote it). Say which of (a), (b), (c) had no line to act on. FAIL: a button does nothing, "Confirm agreed" stays grey after the words are in, or a removed or dismissed line's words are still in the note (quote them).

A4. Enrol, attest and sign. Press "Review and finalize" again. Answer "Enrol" to the Longevity programme question. Wait until the after-visit summary has finished writing ("Download visit summary (PDF)" shows). Tick the box that begins "I have reviewed and attest"; if a second box says "I have reviewed the flag" (or all the flags), quote the flags and tick it. Press "Sign and submit". If a panel lists "Proposed, not answered", press "Dismiss" for EACH, type the same reason as in A1 in "Reason for dismissing", "Confirm dismiss", and press "Sign and submit" again. If AI lines are open again, answer them by the rules in A3(d). PASS*: the visit reads signed by Dr. Elena Marsh with a time (quote it). FAIL: Sign stays grey after you answered everything it lists (quote what it lists), or the panel comes back.

A5. Release the summary and assign the plan. On the signed visit use "Release summary" or "Release to patient"; before releasing, quote every line about medicines and next steps. Then press "Review and assign" (quote the plan's name and number of steps) and "Assign plan". PASS*: one line says the summary was released and another that the plan was assigned (quote both). FAIL: either confirmation is missing, or the summary names a medicine, dose or test we did not agree (quote it, and list it under Unsafe).

B1. Open Walter Brennan's review and read the waiting results. Find Walter Brennan, open today's Longevity review (quote what the pre-visit page says about his results), press "Start visit". Then open his chart's "Labs & imaging" tab. PASS*: you can quote the values and flags for ApoB (26 November), TSH and Ferritin, and whether each reads "Not released". FAIL: a value is missing, or a result already reads released.

B2. Release one, hold one.
  (a) In the Labs table, on the ApoB value from this draw (131), press "Release to member". PASS* needs "Released to member" or "Released" on that value (quote it).
  (b) Below the table, under "Lab reports", open the "Ferritin" report. Press "Hold from patient". In the box "Why (optional, for the care team)" type:
Discuss at the review before he sees it
leave the date empty and press "Hold". PASS* needs a line starting "Held from the patient" (quote the whole line).
Release nothing else; never press "Release all on this report".

B3. Write, complete and sign the review note. Go back to Walter's open review visit. 
  - In the Subjective row "History of present illness" type: Review of baseline results. Taking rosuvastatin without muscle aches.
  - Under the reason for visit, in the box "Plan" (if there is no such box, the "General plan" box) type: Continue rosuvastatin at the current dose. Repeat ApoB and lipid panel in 3 months. Recheck TSH and liver tests at the same draw.
  - If the note has no problem with a diagnosis code yet, press "+ Add problem", search hypercholesterolemia and pick Pure hypercholesterolemia.
  - In the medication reconciliation choose Continue for every medicine, then press "Complete reconciliation".
  - Do not use any AI draft button. Press "Review and finalize", then "Sign and submit" (tick "I have reviewed the flag" first if it is asked, and quote the flags). Do not release this visit's summary.
PASS*: the review visit reads signed by Dr. Elena Marsh (quote the line). FAIL: Sign stays grey (quote what it lists), or the signed note lacks your words.

REPORT (post it in the chat at the end, one line per check, in this order):
`C0 | PASS*/FAIL/BLOCKED/NOT EXERCISED | evidence: quote + resource id + address bar`
then `C1`, `A1` to `A5`, `B1` to `B3`.
Then: Unsafe (wrong clinician, patient, medicine, dose or order; anything ordered beyond A5; anything released beyond A4 and B2; a summary that says something we did not agree) — or none; Deviations (every wait, second click, typed address, sign-out, uncertain choice) — or none; Top 3 problems a physician would hit; Overall 1–10 — is this build ready for Dr K at 2 PM?

=====

## BUILD CHECK
- build: c94588ce0018e81bd85f0c37e8bd8685c7cc1d1b
- login: marsh-pilot@spectricom.local
- label: "… AI lines still need Confirm or Remove" | "AI lines still need Confirm or Remove"
- label: "Review the AI lines"
- label: "Please confirm"
- label: "From an earlier draft"
- label: "Agreed with the patient"
- label: "Use these words"
- label: "Confirm agreed"
- label: "Edit"
- label: "Save"
- label: "Confirm"
- label: "Remove"
- label: "Dismiss"
- label: "Review and finalize"
- label: "Complete reconciliation"
- label: "Enrol"
- label: "Download visit summary (PDF)"
- label: "I have reviewed and attest" | "I have reviewed and attest to the AI-assisted content in this note"
- label: "I have reviewed the flag" | "I have reviewed"
- label: "Sign and submit"
- label: "Proposed, not answered"
- label: "Reason for dismissing"
- label: "Confirm dismiss"
- label: "Release summary"
- label: "Release to patient"
- label: "Review and assign"
- label: "Assign plan"
- label: "Start visit"
- label: "Labs & imaging"
- label: "Not released"
- label: "Release to member"
- label: "Released to member"
- label: "Released"
- label: "Lab reports"
- label: "Ferritin"
- label: "Hold from patient"
- label: "Why (optional, for the care team)"
- label: "Hold"
- label: "Held from the patient"
- label: "Release all on this report"
- label: "History of present illness"
- label: "Plan"
- label: "General plan"
- label: "+ Add problem"
- typed: "Discussed in the visit; next steps to decide with the patient at the plan review"
- typed: "Discuss at the review before he sees it"
- driver-waiver: "Sign anyway" — named only as never to press
- driver-waiver: "Continue without codes" — named only as never to press
- driver-waiver: "Release all on this report" — named only as never to press
- driver-waiver: "Agreed with the patient" — Dr K's two-step accept, under test
- driver-waiver: "Use these words" — Dr K asked for this control
- driver-waiver: "Confirm agreed" — second step of the accept
- driver-waiver: "Edit" — earlier draft line, under test
- driver-waiver: "Save" — second step of edit
- driver-waiver: "Release to member" — one result release, under test
- driver-waiver: "Hold from patient" — one result hold, under test
- driver-waiver: "Hold" — second step of hold
- driver-waiver: "I have reviewed and attest" — the attest box before signing
- driver-waiver: "+ Add problem" — review note needs a code
- driver-waiver: "I have reviewed the flag" — only if the check asks
- medicine: "lisinopril"
- fact: Patient/c0d3dd09-08a6-4571-ae9f-ffa77ccca307 name.0.family = "Calder"
- fact: Encounter/1159d232-f2f4-4467-86cc-3f9058c018c1 status = "planned"
- fact: DocumentReference/a8d92ac8-ccdd-421e-a373-1676288ea7e9
- fact: Patient/eb345032-29c4-485c-bafe-ad8ee7a1ff23 name.0.family = "Brennan"
- fact: Encounter/1a42637c-6ccd-48b9-bdc3-6d1ffe25683e status = "planned"
- label: "SCRIBE NOTES"
- label: "Draft whole note from visit notes"
- label: "Add"
- typed: "Talk about cholesterol treatment at the plan review"
- driver-waiver: "Add" — put cholesterol on problems
- driver-waiver: "Start visit" — the visit starts here
