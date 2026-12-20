// [PILOT-T1-JOURNEY-1] The scripted T1 journey's browser: one headless Chromium at T1_VIEWPORT px (1008 by default)
// behind a loopback HTTP endpoint that takes one JSON op per POST and answers JSON. Productised from S7-CORE-76 Lane P's
// drv.mjs (~/_eos/s7core76/laneP/drv.mjs). Driven only by scripts/pilot_t1.py, which starts it as its own process
// group and stops it by that group id. The synthetic password comes in SYNTH_PW and is typed into the first password
// field — never returned, logged or printed.
//   env: T1_PLAYWRIGHT (path of @playwright/test/index.mjs in the pilot tree), T1_APP (http://localhost:3006),
//        T1_PORT (loopback port), T1_VIEWPORT (px), SYNTH_PW
import http from 'node:http';

const { chromium } = await import(process.env.T1_PLAYWRIGHT);
const PW = process.env.SYNTH_PW || '';
const APP = (process.env.T1_APP || 'http://localhost:3006').replace(/\/$/, '');
const W = Number(process.env.T1_VIEWPORT || 1008);
const H = 900;
const PORT = Number(process.env.T1_PORT || 7786);
const browser = await chromium.launch({ headless: true });
let ctx;
let page;
const consoleErrors = [];

async function fresh() {
  if (ctx) await ctx.close();
  ctx = await browser.newContext({ viewport: { width: W, height: H }, timezoneId: 'America/New_York' });
  page = await ctx.newPage();
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 300)); });
  page.on('pageerror', (e) => consoleErrors.push('PAGEERROR ' + String(e).slice(0, 300)));
  page.on('dialog', (d) => d.accept());
}

async function uiLogin(path, email) {
  await page.goto(APP + path);
  await page.waitForTimeout(2500);
  await page.locator('input[type=email], input[name=email], input[autocomplete=username]').first().fill(email);
  if (!(await page.locator('input[type=password]').count())) { await page.keyboard.press('Enter'); await page.waitForTimeout(1500); }
  await page.locator('input[type=password]').first().fill(PW);
  await page.keyboard.press('Enter');
  await page.waitForTimeout(7000);
  return { url: page.url() };
}

const mainText = async () => page.evaluate(() => (document.querySelector('main') || document.body).innerText);

async function run(c) {
  const t = c.timeout ?? 8000;
  switch (c.op) {
    case 'newctx': await fresh(); return { ok: true, w: W };
    case 'uilogin': return await uiLogin(c.path, c.email);
    case 'goto': await page.goto(APP + c.path); await page.waitForTimeout(c.ms ?? 3000); return { url: page.url() };
    case 'reload': await page.reload(); await page.waitForTimeout(c.ms ?? 5000); return { url: page.url() };
    // [PILOT-T1-SIGN-PROPOSALS-1] c.within: a by-text / by-label op looks only inside that selector's first match
    case 'click': {
      const scope = c.within ? page.locator(c.within).first() : page;
      const loc = c.sel ? page.locator(c.sel) : scope.getByRole(c.role ?? 'button', { name: c.text, exact: !!c.exact });
      await loc.nth(c.nth ?? 0).click({ timeout: t }); await page.waitForTimeout(c.ms ?? 1500); return { ok: true, url: page.url() };
    }
    case 'clicktext': await page.getByText(c.text, { exact: !!c.exact }).nth(c.nth ?? 0).click({ timeout: t }); await page.waitForTimeout(c.ms ?? 1500); return { ok: true, url: page.url() };
    case 'fill': { const loc = c.sel ? page.locator(c.sel) : (c.within ? page.locator(c.within).first() : page).getByLabel(c.label, { exact: !!c.exact }); await loc.nth(c.nth ?? 0).fill(c.value, { timeout: t }); await page.waitForTimeout(c.ms ?? 500); return { ok: true }; }
    case 'select': { const r = await page.locator(c.sel).nth(c.nth ?? 0).selectOption(c.value, { timeout: t }); await page.waitForTimeout(c.ms ?? 800); return { ok: true, r }; }
    case 'check': { const loc = c.sel ? page.locator(c.sel) : page.getByLabel(c.label, { exact: !!c.exact }); await loc.nth(c.nth ?? 0).check({ timeout: t }); await page.waitForTimeout(c.ms ?? 800); return { ok: true }; }
    // [PILOT-T1-SIGN-STEP-1] wait until c.sel's first match is c.state (visible | hidden | attached | detached) within c.ms
    case 'waitsel': await page.locator(c.sel).first().waitFor({ state: c.state ?? 'visible', timeout: c.ms ?? t }); return { ok: true };
    case 'press': await page.keyboard.press(c.key); await page.waitForTimeout(c.ms ?? 300); return { ok: true };
    case 'wait': await page.waitForTimeout(c.ms); return { ok: true };
    case 'text': { const tx = await mainText(); return { url: page.url(), text: tx.slice(0, c.max ?? 4000) }; }
    case 'waittext': {
      // poll the page text until it contains c.text (c.ms total), e.g. the AI draft's "Drafted" line
      const until = Date.now() + (c.ms ?? 60000);
      while (Date.now() < until) { if ((await mainText()).includes(c.text)) return { ok: true }; await page.waitForTimeout(2000); }
      return { error: `text ${JSON.stringify(c.text)} not seen within ${c.ms ?? 60000} ms` };
    }
    case 'decide': {
      // med reconciliation: every "Decision on <med>" select — c.rules [[substring, value], ...], else c.otherwise
      const sels = page.locator('main select[aria-label^="Decision on"]');
      const n = await sels.count(); const done = [];
      for (let i = 0; i < n; i++) {
        const label = (await sels.nth(i).getAttribute('aria-label')) || '';
        const rule = (c.rules || []).find(([s]) => label.includes(s));
        const value = rule ? rule[1] : c.otherwise;
        await sels.nth(i).selectOption(value, { timeout: t }); await page.waitForTimeout(1200); done.push([label.slice(12, 60), value]);
      }
      return n ? { ok: true, done } : { error: 'no "Decision on" selects on the page' };
    }
    case 'confirmloop': {
      // the AI-line review: press every visible Confirm, then Remove, then Dismiss (as Lane P's T1 did), each re-read
      const r = await page.evaluate(async () => {
        const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
        const vis = (txt) => Array.from(document.querySelectorAll('main button')).filter((b) => b.offsetParent !== null && b.innerText.trim() === txt);
        const log = [];
        for (const name of ['Confirm', 'Remove', 'Dismiss']) {
          for (let k = 0; k < 40; k++) { const b = vis(name)[0]; if (!b) break; b.click(); log.push(name); await sleep(700); }
        }
        return log;
      });
      return { ok: true, pressed: r.length, r: r.join(',') };
    }
    // [PILOT-T1-SIGN-BLOCKERS-1] Finalize's sign bar as it stands (FinalizeBottomBar): Sign enabled / disabled / absent, the
    // held reason, the holds (sign-blockers: sign-blocker-<kind>), the lines (sign-checks: sign-check-<kind>[-<id>] with
    // their class), the note check's flags and its acknowledgement box, the attest box, the "I reviewed them" banner.
    // textContent, not innerText: the flags sit in the collapsed (display:none) review details. Read only.
    case 'signstate': return await page.evaluate(() => {
      const q = (s) => document.querySelector(s);
      const all = (s) => Array.from(document.querySelectorAll(s));
      const txt = (e) => (e ? e.textContent || '' : '').replace(/\s+/g, ' ').replace(/ ▸$/, '').trim();
      const box = (id) => {
        const e = q(`[data-testid="${id}"]`);
        if (!e) return null;
        const i = e.matches('input') ? e : e.querySelector('input[type=checkbox]');
        return i && i.checked ? 'checked' : 'unchecked';
      };
      const ackInput = q('[data-testid="soap-check-ack-checkbox"]');
      const ackLabel = ackInput ? txt((ackInput.labels && ackInput.labels[0]) || ackInput.closest('[data-testid="soap-check-ack-block"]')) : '';
      const btn = q('[data-testid="encounter-sign-button"]');
      return {
        sign: btn ? (btn.disabled ? 'disabled' : 'enabled') : 'absent',
        held: txt(q('[data-testid="sign-held-reason"]')),
        blockers: all('[data-testid="sign-blockers"] [data-testid^="sign-blocker-"]').map((e) => ({ id: e.getAttribute('data-testid').slice(13), text: txt(e) })),
        checks: all('[data-testid="sign-checks"] [data-testid^="sign-check-"]').map((e) => ({ id: e.getAttribute('data-testid').slice(11), cls: e.getAttribute('data-sign-class'), text: txt(e) })),
        flags: all('[data-testid="soap-check-ack-flag"]').map(txt),
        checkAck: box('soap-check-ack-checkbox'),
        checkAckLabel: ackLabel.replace(/Required before Sign and submit$/, '').trim(),
        attest: box('ai-attest-checkbox'),
        restore: !!q('[data-testid="ai-marks-restore-reviewed"]'),
        // [PILOT-T1-SIGN-PROPOSALS-1] the Sign step's interstitial: shown?, its "Proposed, not answered" rows (id = the
        // row's test id after sign-proposal-; the buttons inside are not rows), its force button's words
        warning: !!q('[data-testid="sign-icd-warning"]'),
        proposals: all('[data-testid="sign-proposals"] [data-testid^="sign-proposal-"]:not(button)').map((e) => ({
          id: e.getAttribute('data-testid').slice(14),
          label: txt(e.firstElementChild).replace(/^Proposed, not answered:\s*/, ''),
        })),
        force: txt(q('[data-testid="force-submit-btn"]')),
      };
    });
    // [T1-CHECK-REPORT-ONLY-1] read only: what c.sel matches (first c.max) — its test id, text, a field's value, its box,
    // and how many px of it are on screen (clipped by every scrolling / clipping ancestor, then the window).
    case 'look': return await page.evaluate(({ sel, max }) => {
      const vh = window.innerHeight;
      const all = Array.from(document.querySelectorAll(sel));
      const items = all.slice(0, max).map((e) => {
        const r = e.getBoundingClientRect();
        let top = r.top, bottom = r.bottom;
        for (let a = e.parentElement; a && a !== document.documentElement; a = a.parentElement) {
          if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(a).overflowY)) {
            const ar = a.getBoundingClientRect(); top = Math.max(top, ar.top); bottom = Math.min(bottom, ar.bottom);
          }
        }
        top = Math.max(top, 0); bottom = Math.min(bottom, vh);
        return {
          testid: e.getAttribute('data-testid') || '',
          text: (e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 300),
          value: 'value' in e && typeof e.value === 'string' ? e.value.slice(0, 500) : null,
          top: Math.round(r.top), height: Math.round(r.height), seen: Math.max(0, Math.round(bottom - top)), vh,
          disabled: !!e.disabled || e.getAttribute('aria-disabled') === 'true',
        };
      });
      return { n: all.length, items };
    }, { sel: c.sel, max: c.max ?? 20 });
    case 'errors': return { e: consoleErrors.splice(0) };
    default: return { error: 'unknown op ' + c.op };
  }
}

http.createServer((req, res) => {
  let b = '';
  req.on('data', (d) => (b += d));
  req.on('end', async () => {
    let out;
    try { out = await run(JSON.parse(b)); } catch (e) { out = { error: String(e).slice(0, 600) }; }
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify(out));
  });
}).listen(PORT, '127.0.0.1', () => console.log(`pilot T1 driver on 127.0.0.1:${PORT} at ${W}px`));
