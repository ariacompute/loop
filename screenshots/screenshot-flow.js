async page => {
  // Template driven by screenshots/screenshot.sh:
  //   __E2E_BASE__  -> console URL
  //   __SHOT_DIRS__ -> { en: '/abs/en', zh: '/abs/zh' }
  const base = '__E2E_BASE__';
  const dirs = __SHOT_DIRS__;
  const shots = [];

  const snap = async (en, zh) => {
    // Let React commits / view transitions settle so captured frames are stable.
    // Both locales are captured from the same page state in one pass; the
    // console UI is English-only, so zh files use localized filenames.
    await page.waitForTimeout(150);
    for (const lang of Object.keys(dirs)) {
      const name = lang === 'zh' ? zh : en;
      await page.screenshot({ path: dirs[lang] + '/' + name + '.png' });
    }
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
