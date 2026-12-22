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
const blocked = [];   // [T2-WALK-1] writes naming another patient, stopped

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
    // [T2-WALK-1] from here on, a write (anything but GET) that names a patient other than c.id is stopped in the browser;
    // `blocked` answers what was stopped. Reads that go by POST (a GraphQL query, a batch of GETs) pass.
    case 'onlypatient': {
      const want = String(c.id).toLowerCase();
      await ctx.route('**/*', async (route) => {
        const q = route.request();
        if (['GET', 'HEAD', 'OPTIONS'].includes(q.method())) return route.fallback();
        const said = decodeURIComponent(q.url()) + ' ' + (q.postData() || '');
        const other = (said.match(/Patient\/[0-9a-f]{8}-[0-9a-f-]{27}/gi) || []).find((p) => p.slice(8).toLowerCase() !== want);
        let read = /\$graphql|\/_search$/.test(q.url());
        try { const b = JSON.parse(q.postData() || '{}'); read = read || (b.resourceType === 'Bundle' && (b.entry || []).every((e) => (e.request || {}).method === 'GET')); } catch { /* not JSON: a write */ }
        if (!other || read) return route.fallback();
        blocked.push(q.method() + ' ' + new URL(q.url()).pathname.slice(0, 80) + ' names ' + other);
        return route.abort();
      });
      return { ok: true };
    }
    case 'blocked': return { b: blocked.slice() };
    // [T2-WALK-1] find a control by the words a tester prompt uses, as a person reads the screen: c.kind press | type |
    // choose, c.names (any one), c.near (the row / card holding that text), c.sel (only those elements), c.look (find, do
    // nothing). Answers what it found, or what the screen offers instead. Only visible controls count.
    case 'control': {
      const r = await page.evaluate(({ kind, names, near, sel, nth }) => {
        const norm = (x) => String(x || '').replace(/[’]/g, "'").replace(/[→▸▾›»⌄⌃]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase().replace(/^[ .,:;*…]+|[ .,:;*…]+$/g, '');
        const vis = (e) => { const b = e.getBoundingClientRect(); const c = getComputedStyle(e); return b.width > 0 && b.height > 0 && c.visibility !== 'hidden' && c.display !== 'none'; };
        const own = (e) => Array.from(e.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ').trim();
        const labelled = (e) => (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map((i) => (document.getElementById(i) || {}).textContent).join(' ');
        const isBox = (e) => e.matches('textarea, select, [contenteditable=true], [role=textbox], [role=combobox], input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=hidden]):not([type=file])');
        // the words above or before a box that no attribute names: the nearest visible text in the smallest ancestor holding any
        const heading = (e) => {
          for (let a = e.parentElement, i = 0; a && i < 7; a = a.parentElement, i += 1) {
            const texts = Array.from(a.querySelectorAll('*')).filter((x) => !x.contains(e) && !e.contains(x) && own(x) && vis(x)
              && !x.closest('button, [contenteditable=true], textarea, option') && (x.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING));
            if (texts.length) return own(texts[texts.length - 1]);
          }
          return '';
        };
        const called = (e) => {
          const l = e.labels ? Array.from(e.labels).map((x) => x.textContent) : [];
          const base = [e.getAttribute('aria-label'), labelled(e), ...l];
          if (isBox(e)) return [...base, e.getAttribute('placeholder'), heading(e)].filter(Boolean);
          return [...base, e.textContent, e.getAttribute('title'), e.value && e.matches('input[type=button], input[type=submit]') ? e.value : ''].filter(Boolean);
        };
        const role = (e) => e.getAttribute('role') || (e.matches('[contenteditable=true]') ? 'textbox' : e.matches('a') ? 'link' : e.matches('input') ? (e.type || 'textbox') : e.tagName.toLowerCase());
        const pieces = (n) => norm(n).split(/\s*(?:…|\.\.\.)\s*/).filter(Boolean);
        const inOrder = (t, ps) => { let at = 0; for (const p of ps) { const i = t.indexOf(p, at); if (i < 0) return false; at = i + p.length; } return true; };
        // 3 the same words · 2 starts with them · 1 holds them (a press of two words or more, or a … in the name) · 0 no
        const score = (t0, n0) => {
          const t = norm(t0), n = norm(n0), ps = pieces(n0);
          if (!t || !n) return 0;
          if (t === n) return 3;
          if (ps.length > 1 || /…|\.\.\./.test(n0)) return inOrder(t, ps) ? 1 : 0;
          const edge = (i) => !/[a-z0-9]/.test(t[i] || ' ');
          // a box, or a one-word button: only a count, a bracket or a mark may follow (“Continue” is not “Continue all”)
          if (t.startsWith(n) && edge(n.length)) return isBox0 || !n.includes(' ') ? (/^\s*[(*·—:\-\d]/.test(t.slice(n.length)) ? 2 : 0) : 2;
          if (!isBox0 && !n.includes(' ') && t.startsWith(n) && /^\d+\+?$/.test(t.slice(n.length))) return 2;   // “Problems3”
          if (!isBox0 && n.includes(' ') && t.includes(n)) return 1;
          return 0;
        };
        const isBox0 = kind === 'type';
        const PRESS = 'button, a[href], summary, label, input[type=button], input[type=submit], input[type=checkbox], input[type=radio], [role=button], [role=tab], [role=link], [role=menuitem], [role=option], [role=switch], [role=checkbox], [role=radio]';
        const all = (q) => Array.from(document.querySelectorAll(q)).filter(vis);
        let pool; let found = [];
        document.querySelectorAll('[data-walk]').forEach((e) => e.removeAttribute('data-walk'));
        if (sel) {
          pool = all(sel);
          found = pool.map((e) => ({ e, s: names.length ? Math.max(...names.flatMap((n) => (isBox(e) ? called(e) : [e.textContent, ...called(e)]).map((t) => score(t, n)))) : 3 })).filter((x) => x.s);
        } else if (kind === 'type') {
          pool = Array.from(document.querySelectorAll('textarea, select, input, [contenteditable=true], [role=textbox], [role=combobox]')).filter((e) => isBox(e) && vis(e));
          found = pool.map((e) => ({ e, s: Math.max(...names.flatMap((n) => called(e).map((t) => score(t, n)))) })).filter((x) => x.s > 0);
        } else {
          pool = all(PRESS);
          found = pool.map((e) => ({ e, s: Math.max(0, ...names.flatMap((n) => called(e).map((t) => score(t, n)))) })).filter((x) => x.s > 0);
          if (kind === 'choose') {
            const opts = all('select').filter((e) => Array.from(e.options).some((o) => names.some((n) => norm(o.textContent) === norm(n))));
            found = [...opts.map((e) => ({ e, s: 3 })), ...found];
            pool = [...all('select'), ...pool];
          }
        }
        // a card or row: the control whose nearest ancestor holding `near` is the closest
        if (near) {
          const want = norm(near);
          found = found.map((x) => { let d = 0; let a = x.e; if (called(a).some((t) => norm(t).includes(want))) return { ...x, d: 0 }; while (a && !norm(a.textContent).includes(want)) { a = a.parentElement; d += 1; } return { ...x, d: a && a !== document.body && a !== document.documentElement ? d : 99 }; }).filter((x) => x.d < 12);
        }
        found.sort((x, y) => (x.d || 0) - (y.d || 0) || y.s - x.s);
        const inMain = pool.filter((e) => e.closest('main, [role=dialog]'));
        const seen = Array.from(new Set((inMain.length ? inMain : pool).map((e) => (e.matches('select') && kind === 'choose' ? Array.from(e.options).map((o) => o.textContent).join(' / ') : called(e)[0] || '')).map((t) => String(t).replace(/\s+/g, ' ').trim().slice(0, 60)).filter(Boolean))).slice(0, 40);
        const hit = found[nth || 0];
        if (!hit) return { found: false, n: found.length, seen };
        hit.e.setAttribute('data-walk', '1');
        const nm = called(hit.e).find((t) => names.some((n) => score(t, n))) || called(hit.e)[0] || hit.e.textContent;
        return { found: true, n: found.length, control: role(hit.e), on_screen: String(nm || '').replace(/\s+/g, ' ').trim().slice(0, 90), disabled: !!hit.e.disabled || hit.e.getAttribute('aria-disabled') === 'true', select: hit.e.matches('select'), box: isBox(hit.e), tick: hit.e.matches('input[type=checkbox], input[type=radio]') };
      }, { kind: c.kind, names: c.names || [], near: c.near || '', sel: c.sel || '', nth: c.nth ?? 0 });
      r.url = page.url();
      if (!r.found || c.look) return r;
      if (r.disabled) return { ...r, error: 'it is greyed out' };
      const loc = page.locator('[data-walk="1"]').first();
      if (c.kind === 'type' && !r.select) await loc.fill(String(c.value ?? ''), { timeout: t });
      else if (r.select) await loc.selectOption({ label: String(c.value ?? c.names[0]) }, { timeout: t });
      else if (r.tick) await loc.check({ timeout: t });
      else await loc.click({ timeout: t });
      await page.waitForTimeout(c.ms ?? 1500);
      return { ...r, done: true, after: page.url() };
    }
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
