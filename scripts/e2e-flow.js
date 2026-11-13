async page => {
  const base = '__E2E_BASE__';
  const checks = [];
  const mark = name => checks.push(name);
  const fail = name => {
    throw new Error('E2E_FAIL ' + name);
  };

  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=Link console', { timeout: 20000 });
  if ((await page.title()).indexOf('Loop') < 0) fail('page title does not contain Loop');
  mark('console loaded');

  await page.getByRole('link', { name: 'Start authorization' }).click();
  await page.waitForSelector('text=Authorized', { timeout: 25000 });
  mark('OAuth authorization complete');

  const input = page.locator('input[aria-label="Intent input"]');
  await input.fill('Collect one internal resource metrics snapshot');
  await input.press('Enter');
  await page.waitForSelector('text=Resource metrics', { timeout: 25000 });
  mark('A2UI streamed resource metrics');

  await page.getByRole('button', { name: 'Collect again' }).click();
  await page.waitForSelector('text=Passed tunnel and two-gate checks', { timeout: 25000 });
  mark('interaction feedback triggered next round');

  await page.getByRole('button', { name: 'Auth & audit' }).click();
  await page.waitForSelector('text=Two-gate quadrants', { timeout: 15000 });
  const quadrantRows = await page.locator('table tbody tr').count();
  if (quadrantRows !== 4) fail('quadrant matrix should have 4 rows, got ' + quadrantRows);
  mark('audit page two-gate matrix');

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
  mark('backend status revoked=true');

  return 'E2E_PASS ' + checks.length + ' items: ' + checks.join(' / ');
}
