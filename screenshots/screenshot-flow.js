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

    // The console polls status and audit every 4s. Defer those callbacks so a
    // capture can refresh on demand instead of freezing the console at mount
    // time; the 1s countdown interval stays native.
    const nativeSetInterval = window.setInterval;
    window.__shotIntervals = [];
    window.setInterval = function (callback, delay, ...args) {
      if (typeof delay === "number" && delay >= 4000) {
        window.__shotIntervals.push(() => callback(...args));
        return 0;
      }
      return nativeSetInterval.call(this, callback, delay, ...args);
    };
    window.__shotFlushIntervals = async () => {
      for (const callback of [...window.__shotIntervals]) {
        try {
          await callback();
        } catch (reason) {
          console.error("deferred screenshot interval failed", reason);
        }
      }
    };

    // Track only short-lived JSON requests; the AG-UI SSE stream must stay open.
    const nativeFetch = window.fetch.bind(window);
    window.__shotPendingJson = 0;
    window.__shotWaitJsonIdle = async () => {
      for (let i = 0; i < 100; i += 1) {
        if (window.__shotPendingJson === 0) return;
        await new Promise((resolve) => setTimeout(resolve, 20));
      }
    };
    window.fetch = async (input, init) => {
      const target = typeof input === "string" ? input : input.url;
      const path = new URL(target, window.location.href).pathname;
      const tracked = path === "/api/status" || path === "/api/audit";
      if (tracked) window.__shotPendingJson += 1;
      try {
        const response = await nativeFetch(input, init);
        if (path !== "/api/status" || !response.ok) return response;
        const payload = await response.json();
        if (payload?.auth?.authenticated) {
          // A stable expiry makes the countdown label and scaleX ratio constant;
          // React's 1s re-render can no longer reintroduce a drifting transform.
          payload.auth.expires_at = frozen / 1000 + 900;
        }
        return new Response(JSON.stringify(payload), {
          status: response.status,
          statusText: response.statusText,
          headers: new Headers(response.headers),
        });
      } finally {
        if (tracked) window.__shotPendingJson -= 1;
      }
    };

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
        '*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}' +
        // content-visibility:auto remembers the size of off-screen log rows;
        // that remembered size can differ by ~2px across runs and shift the
        // rows below. Force real layout for the capture only.
        '.log-row{content-visibility:visible!important;contain-intrinsic-size:auto!important}';
    });
    // Refresh deferred 4s polls on demand and wait for their JSON commits. This
    // keeps captured state fresh without letting a timer fire mid-capture.
    await page.evaluate(async () => {
      if (typeof window.__shotFlushIntervals === 'function') await window.__shotFlushIntervals();
      if (typeof window.__shotWaitJsonIdle === 'function') await window.__shotWaitJsonIdle();
    });
    // Let React commits / view transitions settle first; normalising before
    // this wait would be undone by the next audit/status render.
    await page.waitForFunction(() => !window.__shotTransitions, null, { timeout: 5000 })
      .catch(() => {});
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(300);
    await page.evaluate(() => {
      // Fingerprints, task ids, jti and wall-clock times are random per run;
      // normalise them immediately before the capture. The countdown is already
      // normalised at the /api/status boundary, so no CSSOM pin is needed.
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
          .replace(/\b\d+ entries\b/g, '0 entries')
          .replace(/\b\d+ messages\b/g, '0 messages');
        if (normalised !== text) patches.push([node, normalised]);
      }
      for (const [node, value] of patches) node.nodeValue = value;
    });
  };

  // Three identical consecutive frames mean late renders/overlays have settled.
  // Re-check three more frames after writing: a repaint between comparison and
  // write (or after it) must fail the capture instead of producing a lucky frame.
  const stableSnap = async (path) => {
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const frames = [];
      for (let i = 0; i < 3; i += 1) {
        frames.push(await page.screenshot({ animations: 'disabled' }));
        await page.waitForTimeout(150);
      }
      if (!frames[0].equals(frames[1]) || !frames[1].equals(frames[2])) continue;
      await page.screenshot({ path, animations: 'disabled' });
      let stable = true;
      for (let i = 0; i < 3; i += 1) {
        await page.waitForTimeout(150);
        const after = await page.screenshot({ animations: 'disabled' });
        if (!after.equals(frames[2])) {
          stable = false;
          break;
        }
      }
      if (stable) return;
    }
    fail('unstable frame ' + path);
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
