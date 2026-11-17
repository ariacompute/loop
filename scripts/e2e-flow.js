async page => {
  const base = '__E2E_BASE__';
  const checks = [];
  const mark = name => checks.push(name);
  const fail = name => { throw new Error('E2E_FAIL ' + name); };

  // Wait until the page shows `text` (substring match) or fail with context.
  const expectText = async (text, timeout = 25000) => {
    try {
      await page.getByText(text, { exact: false }).first().waitFor({ timeout });
    } catch (err) {
      fail('expected to see "' + text + '" within ' + timeout + 'ms');
    }
  };

  // The right-hand "Two-gate check" panel exposes an allow/deny badge that
  // reflects the live decision (deny is driven by the last rejected request).
  // Locate it via its exact panel title, then walk up to the owning <section>
  // (a case-insensitive substring match would also catch the canvas' flow_status
  // text "...two-gate checks..."). Wait for the badge to *become* the expected
  // value rather than reading it once, so we never race React's commit.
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

  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=Link console', { timeout: 20000 });
  const title = await page.title();
  if (title.indexOf('Loop Security Agent Console') < 0) fail('page title is not the Loop console: ' + title);
  mark('console loaded');

  await page.getByRole('link', { name: 'Start authorization' }).click();
  await page.waitForSelector('text=Authorized', { timeout: 25000 });
  mark('OAuth authorization complete');

  // --- happy path: read-only metrics through both gates ---
  const input = page.locator('input[aria-label="Intent input"]');
  // Submit via the Composer button. click() itself waits for the button to be
  // enabled (actionability), so a round still streaming — during which the form is
  // disabled — never swallows the submit.
  const submit = async (text) => {
    await input.fill(text);
    await page.getByRole('button', { name: 'Start orchestration' }).click();
  };
  await submit('Collect one internal resource metrics snapshot');
  await expectText('A2UI canvas');
  await expectText('Passed tunnel and two-gate checks');
  // The official A2UI 1.0 basic-catalog renderer emits template children as
  // `<div class="a2ui-list-item-none">` (it only uses <li> when the legacy
  // `listStyle` prop is set, which the v1.0 List schema does not expose).
  // The old custom renderer used <li>; that selector is stale after M13.
  const metricLines = await page.locator('.a2ui-list-item-none', { hasText: '=' }).count();
  if (metricLines < 1) fail('no metric line rendered in the A2UI list');
  mark('A2UI streamed resource metrics with ' + metricLines + ' metric line(s)');

  // A2UI 1.0 official basic catalog: multiple surfaces + Tabs; expressions are evaluated by web-core.
  await expectText('surface:main');
  await expectText('surface:insights');
  // The official basic-catalog Tabs renderer emits plain <button class="a2ui-tab-button">
  // elements with no `role="tab"`, so the old role-based selector no longer matches.
  if ((await page.locator('.a2ui-tab-button').count()) < 2) fail('A2UI Tabs component did not render');
  await expectText('Two-gate verification');
  mark('A2UI 1.0 official surfaces and Tabs rendered');

  await expectGate('allow');
  mark('two-gate badge shows allow on happy path');

  // --- interaction feedback: the streamed "Collect again" button drives a new round ---
  await page.getByRole('button', { name: 'Collect again' }).click();
  await expectText('Passed tunnel and two-gate checks');
  mark('interaction feedback triggered next round');

  // --- negative scope path: a read-only token must not reach the write tool ---
  await submit('Write a note as a demo');
  await expectText('SCOPE_DENIED');
  await expectGate('deny');
  mark('scope gate rejected write with SCOPE_DENIED');

  // --- recovery: the scope denial is per-request, a fresh read round passes again ---
  await submit('Collect one internal resource metrics snapshot');
  await expectText('Passed tunnel and two-gate checks');
  await expectGate('allow');
  mark('two-gate recovered to allow on read round');

  // --- negative network path: removing the allow-listed peer fails the first gate ---
  await page.getByRole('button', { name: 'Remove allow-listed peer' }).click();
  await page.waitForSelector('text=Removed peer', { timeout: 15000 });
  await submit('Collect one internal resource metrics snapshot');
  await expectText('PEER_NOT_ALLOWED');
  await expectGate('deny');
  mark('network gate rejected request with PEER_NOT_ALLOWED');

  // --- audit page: the static two-gate quadrant matrix ---
  await page.getByRole('button', { name: 'Auth & audit' }).click();
  await page.waitForSelector('text=Two-gate quadrants', { timeout: 15000 });
  const quadrantRows = await page.locator('table tbody tr').count();
  if (quadrantRows !== 4) fail('quadrant matrix should have 4 rows, got ' + quadrantRows);
  mark('audit page two-gate matrix has 4 quadrants');

  // --- revocation makes the token unusable even though it is still signed ---
  await page.getByRole('button', { name: 'Revoke token' }).click();
  await page.waitForSelector('text=Token revoked', { timeout: 15000 });
  mark('revocation success toast');

  await page.getByRole('button', { name: 'Link console' }).click();
  await page.waitForSelector('text=This session has no usable token', { timeout: 20000 });
  mark('UI lost authorization after revocation');

  const status = await page.evaluate(async () => {
    const response = await fetch('/api/status', { credentials: 'include' });
    return response.json();
  });
  if (!status.auth.revoked) fail('backend status.auth.revoked was not set to true');
  if (!Array.isArray(status.auth.scopes) || !status.auth.scopes.includes('mcp:read')) {
    fail('backend status did not report the granted mcp:read scope');
  }
  mark('backend status revoked=true with mcp:read scope');

  return 'E2E_PASS ' + checks.length + ' items: ' + checks.join(' / ');
}
