async page => {
  // Template driven by screenshots/screenshot.sh:
  //   __E2E_BASE__  -> console URL
  //   __SHOT_DIRS__ -> { en: '/abs/en', zh: '/abs/zh' }
  const base = '__E2E_BASE__';
  const dirs = __SHOT_DIRS__;
  const shots = [];
  // Screenshots exercise the synchronous fallback path: no view-transition
  // pseudo-element can dim a captured frame mid-switch.
  await page.emulateMedia({ reducedMotion: 'reduce' });

  // Pin the clock once at page load: the auth countdown and event timestamps
  // would otherwise differ on every run even with identical UI state. Explicit
  // `new Date(ts)` parsing is preserved, only now()/zero-arg Date are frozen.
  await page.addInitScript(() => {
    const RealDate = Date;
    const frozen = RealDate.now();
    class FrozenDate extends RealDate {
      constructor(...args) {
        if (args.length === 0) super(frozen);
        else super(...args);
      }
    }
    FrozenDate.now = () => frozen;
    window.Date = FrozenDate;

    // Tab switches use startViewTransition; its pseudo-element dims the whole
    // frame while running. Track it so the capture can wait for completion.
    const nativeTransition = document.startViewTransition;
    if (typeof nativeTransition === 'function') {
      document.startViewTransition = function (update) {
        const transition = nativeTransition.call(this, update);
        window.__shotTransitions = (window.__shotTransitions || 0) + 1;
        const done = () => { window.__shotTransitions -= 1; };
        transition.finished.then(done, done);
        return transition;
      };
    }
  });

  const settle = async () => {
    await page.evaluate(() => {
      // State assertions already ran; toasts and modal dialogs must not win the
      // race against the screenshot (they used to hide up to 75% of a frame).
      for (const dialog of Array.from(document.querySelectorAll('dialog[open]'))) {
        dialog.close();
      }
      for (const el of Array.from(document.querySelectorAll('[role="status"].toast-surface'))) {
        if (typeof el.hidePopover === 'function' && el.matches(':popover-open')) el.hidePopover();
        el.style.setProperty('display', 'none', 'important');
      }
      let style = document.getElementById('__shot_style');
      if (!style) {
        style = document.createElement('style');
        style.id = '__shot_style';
        document.head.appendChild(style);
      }
      style.textContent =
        '*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}';
    });
    // Let React commits / view transitions settle first; normalising before
    // this wait would be undone by the next audit/status render.
    await page.waitForFunction(() => !window.__shotTransitions, null, { timeout: 5000 })
      .catch(() => {});
    await page.waitForTimeout(300);
    await page.evaluate(() => {
      // The countdown ratio depends on how many ms the token had left when the
      // page loaded; pin the compositor bar so its width cannot vary.
      for (const bar of Array.from(document.querySelectorAll('[role="progressbar"] > div'))) {
        bar.style.setProperty('transform', 'scaleX(1)', 'important');
      }
      // Fingerprints, task ids, jti and wall-clock times are random per run;
      // normalise them immediately before the capture.
      const patches = [];
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const text = node.nodeValue || '';
        const normalised = text
          .replace(/sha256:[0-9a-f]{8}/gi, 'sha256:00000000')
          .replace(/\b[0-9a-f]{8}\b/g, '00000000')
          .replace(/\b\d{2}:\d{2}:\d{2}\b/g, '00:00:00')
          .replace(/\b\d{2}:\d{2}\b/g, '00:00')
          .replace(/seq #\d+/g, 'seq #0')
          .replace(/\b\d+ entries\b/g, '0 entries');
        if (normalised !== text) patches.push([node, normalised]);
      }
      for (const [node, value] of patches) node.nodeValue = value;
    });
  };

  // Two identical consecutive frames mean late renders/overlays have settled.
  const stableSnap = async (path) => {
    let previous = null;
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const frame = await page.screenshot({ animations: 'disabled' });
      if (previous && previous.equals(frame)) break;
      previous = frame;
      await page.waitForTimeout(120);
    }
    await page.screenshot({ path, animations: 'disabled' });
  };

  const snap = async (en, zh) => {
    await settle();
    // Both locales are captured from the same page state in one pass; the
    // console UI is English-only, so zh files use localized filenames.
    for (const lang of Object.keys(dirs)) {
      const name = lang === 'zh' ? zh : en;
      await stableSnap(dirs[lang] + '/' + name + '.png');
    }
    // Toasts are hidden only for the frame; later steps still assert on them.
    await page.evaluate(() => {
      for (const el of Array.from(document.querySelectorAll('[role="status"].toast-surface'))) {
        el.style.removeProperty('display');
      }
    });
    shots.push(en);
  };

  const fail = name => { throw new Error('SHOT_FAIL ' + name); };

  const expectText = async (text, timeout = 25000) => {
    try {
      await page.getByText(text, { exact: false }).first().waitFor({ timeout });
    } catch (err) {
      fail('expected to see "' + text + '" within ' + timeout + 'ms');
    }
  };

  const expectGate = async (expected) => {
    const panel = page.getByText('Two-gate check', { exact: true });
    const section = panel.locator('xpath=ancestor::section');
    const badge = section.getByText(new RegExp('^(' + expected + ')$')).first();
    try {
      await badge.waitFor({ timeout: 8000 });
    } catch (err) {
      const actual = await section.getByText(/^(allow|deny)$/).first().innerText().catch(() => 'unknown');
      fail('two-gate badge expected ' + expected + ' but was ' + actual.trim());
    }
  };

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=Link console', { timeout: 20000 });
  const title = await page.title();
  if (title.indexOf('Loop Security Agent Console') < 0) fail('page title is not the Loop console: ' + title);
  await snap('01-unauthorized', '01-未授权');

  await page.getByRole('link', { name: 'Start authorization' }).click();
  await page.waitForSelector('text=Authorized', { timeout: 25000 });
  await snap('02-authorized', '02-已授权');

  const input = page.locator('input[aria-label="Intent input"]');
  const submit = async (text) => {
    await input.fill(text);
    await page.getByRole('button', { name: 'Start orchestration' }).click();
  };

  await submit('Collect one internal resource metrics snapshot');
  await expectText('A2UI canvas');
  await expectText('Passed tunnel and two-gate checks');
  await expectText('surface:insights');
  await expectGate('allow');
  await snap('03-metrics-canvas', '03-指标画布');

  await submit('Write a note as a demo');
  await expectText('SCOPE_DENIED');
  await expectGate('deny');
  await snap('04-scope-denied', '04-范围拒绝');

  await submit('Collect one internal resource metrics snapshot');
  await expectText('Passed tunnel and two-gate checks');
  await expectGate('allow');

  const statusBefore = await page.evaluate(async (url) => {
    const response = await fetch(url, { credentials: 'include' });
    return response.json();
  }, base + '/api/status');
  const realTunnel = statusBefore?.network?.e2e_encrypted === true;
  await page.getByRole('button', { name: 'Remove allow-listed peer' }).click();
  await page.waitForSelector('text=Removed peer', { timeout: 15000 });
  await submit('Collect one internal resource metrics snapshot');
  if (realTunnel) {
    // A real tailcat serve --allow=none refuses the handshake before mcp.guard,
    // so the UI reports an unreachable MCP instead of a gate deny.
    await expectText('MCP_UNREACHABLE');
  } else {
    await expectText('PEER_NOT_ALLOWED');
    await expectGate('deny');
  }
  await snap('05-peer-not-allowed', '05-对端拒绝');

  await page.getByRole('button', { name: 'Auth & audit' }).click();
  await page.waitForSelector('text=Two-gate quadrants', { timeout: 15000 });
  await snap('06-audit-quadrants', '06-审计四象限');

  await page.getByRole('button', { name: 'Revoke token' }).click();
  await page.waitForSelector('text=Token revoked', { timeout: 15000 });
  await snap('07-token-revoked', '07-令牌已撤销');

  await page.getByRole('button', { name: 'Link console' }).click();
  await page.waitForSelector('text=This session has no usable token', { timeout: 20000 });
  await snap('08-lost-authorization', '08-授权已失效');

  return 'SHOT_PASS ' + shots.length + ' states x ' + Object.keys(dirs).length + ' locales: ' + shots.join(', ');
}
