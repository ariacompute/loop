async page => {
  const base = '__E2E_BASE__';
  const authMode = '__E2E_AUTH_MODE__';
  const kcUser = '__E2E_KC_USER__';
  const kcPassword = '__E2E_KC_PASSWORD__';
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

  // Exact text avoids substring collisions: the pre-auth banner contains "unauthorized".
  const expectExact = async (text, timeout = 10000) => {
    try {
      await page.getByText(text, { exact: true }).first().waitFor({ timeout });
    } catch (err) {
      fail('expected exact text "' + text + '" within ' + timeout + 'ms');
    }
  };

  const fetchJson = (path) =>
    page.evaluate(async (url) => {
      const response = await fetch(url, { credentials: 'include' });
      return { status: response.status, body: await response.json().catch(() => null) };
    }, path);

  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=Link console', { timeout: 20000 });
  const title = await page.title();
  if (title.indexOf('Loop Security Agent Console') < 0) fail('page title is not the Loop console: ' + title);
  mark('console loaded');

  await page.getByRole('link', { name: 'Start authorization' }).click();
  if (authMode === 'keycloak') {
    // Real OIDC flow: Keycloak 26 login page and the explicit consent screen.
    // Prefer element ids/names over locale-dependent button text (realm is zh-CN by default).
    await page.locator('#username').waitFor({ timeout: 25000 });
    await page.locator('#username').fill(kcUser);
    await page.locator('#password').fill(kcPassword);
    await page.locator('#kc-login').click();
    try {
      // Keycloak 26 renders the grant screen at login-actions/required-action
      // with button#kc-login[name=accept] ("Yes"), independent of locale.
      await page.waitForURL(/login-actions\/required-action/, { timeout: 15000 });
      await page.locator('button[name="accept"]').click();
    } catch (err) {
      // A previous browser session may already have an active consent grant.
    }
    mark('Keycloak login and consent completed');
  }
  await expectExact('Authorized', 25000);
  mark('OAuth authorization complete');

  if (authMode === 'keycloak') {
    const authStatus = await fetchJson('/api/status');
    if (authStatus.body?.auth?.mode !== 'keycloak' || authStatus.body?.auth?.authenticated !== true) {
      fail('Keycloak session was not verified by /api/status');
    }
    mark('Keycloak auth mode and verified session reported by backend');
  }

  // --- shell health: badges and capability declarations come from /api/status ---
  for (const label of ['auth', 'tunnel', 'orchestra', 'a2ui', 'PoC, not for production']) {
    await expectExact(label);
  }
  for (const value of [authMode, 'up', 'ready', 'strict']) {
    await expectExact(value);
  }
  mark('topbar health badges reflect ' + authMode + ' auth and ready layers');

  for (const label of [
    'Four-layer health', 'Auth', 'Tunnel', 'Orchestration', 'Presentation', 'Resource',
  ]) {
    await expectExact(label);
  }
  for (const skill of ['read_metrics', 'write_note']) {
    await expectExact(skill);
  }
  mark('four-layer health and AgentCard skill chips rendered');

  for (const step of [
    'OAuth consent', 'Tunnel ready', 'Capability discovery & delegation', 'Incremental UI render',
  ]) {
    await expectExact(step);
  }
  mark('flow timeline shows completed five-step chain');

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

  // --- native audit dialog: Details opens it and the close button returns to the console ---
  const detailButton = page.locator('button[aria-label^="View details for event "]').first();
  await detailButton.waitFor({ timeout: 10000 });
  await detailButton.click();
  await page.getByRole('heading', { name: 'Event details' }).waitFor({ timeout: 10000 });
  await page.getByRole('button', { name: 'Close event details' }).click();
  await page.locator('dialog.audit-dialog').waitFor({ state: 'hidden', timeout: 10000 });
  mark('audit event detail dialog opened and closed');

  // --- composer presets fill the intent without sending a round ---
  await page.getByRole('button', { name: 'Read audit summary' }).click();
  if ((await input.inputValue()) !== 'Read the internal data snapshot and generate a summary') {
    fail('composer preset did not fill the expected intent');
  }
  mark('composer preset filled the intent input');

  // --- footer reflects live AG-UI / tunnel state from /api/status ---
  const footer = await page.locator('footer').innerText();
  const preStatus = await fetchJson('/api/status');
  const relayText = preStatus.body?.network?.e2e_encrypted === false
    ? 'Relay loopback (degraded)'
    : 'Direct tunnel';
  if (!footer.includes(relayText)) fail('footer tunnel mode expected ' + relayText);
  if (!/AG-UI idle/.test(footer) || !/\d+ msg/.test(footer)) {
    fail('footer missing AG-UI idle or message count');
  }
  mark('footer reports AG-UI state, tunnel mode and message count');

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

  // --- capability negative: an intent outside the AgentCard never delegates ---
  await submit('Describe the weather in Paris');
  await expectText('CAPABILITY_DENIED');
  mark('undeclared capability rejected with CAPABILITY_DENIED');

  // --- platform API from the browser: AG-UI catalog and merged AgentCards ---
  const catalog = await fetchJson('/api/catalog');
  if (catalog.status !== 200) fail('catalog endpoint status ' + catalog.status);
  for (const event of ['RUN_STARTED', 'CUSTOM', 'STATE_DELTA']) {
    if (!catalog.body.agui.events.includes(event)) fail('catalog missing AG-UI event ' + event);
  }
  for (const custom of ['loop:a2ui', 'loop:audit', 'loop:done', 'loop:envelope', 'loop:gate']) {
    if (!catalog.body.agui.customEvents.includes(custom)) fail('catalog missing custom event ' + custom);
  }
  mark('catalog advertises AG-UI 1.0 and envelope/gate custom events');

  const cards = await fetchJson('/api/cards');
  if (!cards.body?.orchestrator?.skills?.some(s => s.id === 'read_metrics')) {
    fail('orchestrator card missing read_metrics');
  }
  if (!cards.body?.merged?.skills?.some(s => s.id === 'read_metrics')) {
    fail('merged card missing kernel skill');
  }
  mark('AgentCard merge endpoint exposes kernel skills');

  const mergedCard = await fetchJson('/api/cards.merged');
  const skillIds = card => (card?.skills ?? []).map(s => s.id).sort().join(',');
  if (mergedCard.status !== 200 || skillIds(mergedCard.body?.card) !== skillIds(cards.body?.merged)) {
    fail('cards.merged did not match the merged AgentCard');
  }
  mark('cards.merged exposes the same merged AgentCard');

  // --- gate approval boundary: forged/unknown decisions must fail closed ---
  const unknownGate = await page.request.post(base + '/api/gates/e2e-no-pending/decision', {
    data: { gate: 'before_dispatch', approved: true },
  });
  const unknownGateBody = await unknownGate.json();
  if (unknownGate.status() !== 409 || unknownGateBody?.detail?.code !== 'GATE_REQUIRED') {
    fail('unknown gate task should be rejected with GATE_REQUIRED');
  }
  const malformedGate = await page.request.post(base + '/api/gates/e2e-no-pending/decision', {
    data: 'not-json',
  });
  if (malformedGate.status() !== 400) fail('malformed gate decision should be rejected');
  mark('gate decision endpoint fails closed for unknown task and malformed body');

  // Node-side fetch keeps the intentional 401 out of the browser console.
  const anonymousResponse = await fetch(base + '/api/cards.merged');
  const anonymousBody = await anonymousResponse.json().catch(() => null);
  if (anonymousResponse.status !== 401 || anonymousBody?.detail?.code !== 'SESSION_MISSING') {
    fail('anonymous cards.merged request should be rejected with SESSION_MISSING');
  }
  mark('read-only platform endpoints reject anonymous requests');

  // --- platform API from the browser: storage / plugin / adapter layer summary ---
  const plugins = await fetchJson('/api/plugins');
  const statusLayers = (await fetchJson('/api/status')).body?.layers ?? {};
  if (!Array.isArray(plugins.body?.plugins)) fail('plugins endpoint did not return an array');
  for (const key of ['contracts', 'components', 'plugins', 'adapters']) {
    if (!statusLayers[key]) fail('status.layers missing ' + key);
  }
  if (!['memory', 'postgres', 'agentmem'].includes(statusLayers.contracts?.storage?.backend)) {
    fail('unknown storage backend in status');
  }
  if ((statusLayers.adapters?.kinds ?? []).length !== 4) {
    fail('adapter kinds should contain four integrations');
  }
  mark('status exposes storage/plugin/adapter layers without secrets');

  // --- optional positive gate path: only when the sample plugin pack is installed ---
  // The default demo keeps LOOP_PLUGIN_PACK empty, so this branch is intentionally
  // conditional; the fail-closed decision endpoint is asserted unconditionally above.
  if ((plugins.body.plugins ?? []).some(p => p.id === 'ext-integrations')) {
    await submit('ops.fault-detect network latency');
    const approval = page.locator('#gate-approval');
    // A low-confidence envelope crosses three mandatory gates; approve each one.
    let approvals = 0;
    for (let attempt = 0; attempt < 4; attempt += 1) {
      try {
        await approval.waitFor({ state: 'visible', timeout: 8000 });
      } catch (err) {
        break;
      }
      await approval.getByRole('button', { name: '确认通过' }).click();
      await approval.waitFor({ state: 'hidden', timeout: 10000 });
      approvals += 1;
    }
    if (approvals < 1) fail('human gate dialog did not open');
    await expectText('AI 生成');
    mark('human gate approval finalized a low-confidence envelope');
  }

  // --- plugin lifecycle: unload removes the AgentCard skill in the same session ---
  const pluginId = 'e2e-lifecycle-' + Date.now();
  const registered = await page.request.post(base + '/api/plugins', {
    data: {
      id: pluginId,
      version: '0.1.0',
      display_name: 'E2E lifecycle probe',
      capabilities: ['e2e.capability-check'],
      required_scopes: ['mcp:read'],
      skills: [{ id: 'e2e.capability-check', required_scope: 'mcp:read', entry: '' }],
    },
  });
  if (registered.status() !== 200) fail('plugin registration failed: ' + registered.status());
  let lifecycleCard = await fetchJson('/api/cards.merged');
  if (!lifecycleCard.body?.card?.skills?.some(s => s.id === 'e2e.capability-check')) {
    fail('registered plugin skill missing from merged card');
  }
  const unloaded = await page.request.post(base + '/api/plugins/' + encodeURIComponent(pluginId) + '/unload');
  if (unloaded.status() !== 200) fail('plugin unload failed: ' + unloaded.status());
  lifecycleCard = await fetchJson('/api/cards.merged');
  if (lifecycleCard.body?.card?.skills?.some(s => s.id === 'e2e.capability-check')) {
    fail('unloaded plugin skill still present in merged card');
  }
  mark('plugin unload immediately removes its AgentCard skill');

  // --- component endpoints and redacted envelope error contract ---
  const templates = await fetchJson('/api/inspection/templates');
  const stale = await fetchJson('/api/knowledge/stale');
  const graph = await fetchJson('/api/graph/query?source=unknown');
  if (!Array.isArray(templates.body?.templates) || !Array.isArray(stale.body?.stale) ||
      !Array.isArray(graph.body?.edges)) {
    fail('component endpoints did not return arrays');
  }
  // Use the API request context so an intentional 404 does not pollute the page console.
  const missingResponse = await page.request.get(base + '/api/ai-answers/ans-missing');
  const missingAnswer = await missingResponse.json();
  if (missingResponse.status() !== 404 || missingAnswer?.detail?.code !== 'ENVELOPE_INVALID') {
    fail('missing answer should be a redacted ENVELOPE_INVALID 404');
  }
  mark('component endpoints and envelope error contract respond in-browser');

  const auditApi = await fetchJson('/api/audit?limit=120');
  const auditBlob = JSON.stringify(auditApi.body?.events ?? []);
  if (!(auditApi.body?.events?.length > 0)) fail('audit endpoint returned no events');
  if (auditBlob.includes('Bearer ') || auditBlob.includes('eyJ')) {
    fail('audit API leaked a raw token');
  }
  const sensitiveDetailKeys = new Set([
    'subject', 'jti', 'token', 'access_token', 'refresh_token', 'peer', 'peer_key',
    'peer_pubkey', 'public_key', 'psk', 'secret', 'dsn', 'bearer', 'address',
    'tc_address', 'task_id',
  ]);
  // Only task_id may carry a bare 8-hex fingerprint; every other sensitive key
  // must be prefixed, matching audit._redact_detail_value (no shared blind spot).
  const fingerprintPattern = /^[a-z][a-z0-9_-]*:(?:sha256:[0-9a-f]{8}|none)$/;
  const taskPattern = /^(?:[a-z][a-z0-9_-]*:sha256:)?[0-9a-f]{8}$/;
  const checkAuditDetail = (node) => {
    if (Array.isArray(node)) { node.forEach(checkAuditDetail); return; }
    if (!node || typeof node !== 'object') return;
    for (const [key, value] of Object.entries(node)) {
      if (sensitiveDetailKeys.has(key.toLowerCase())) {
        const pattern = key.toLowerCase() === 'task_id' ? taskPattern : fingerprintPattern;
        if (typeof value !== 'string' || !pattern.test(value)) {
          fail(`audit detail leaked a raw ${key}`);
        }
      } else {
        checkAuditDetail(value);
      }
    }
  };
  for (const event of auditApi.body.events) checkAuditDetail(event.detail);
  mark('audit API returns redacted events only');

  // --- harness self-optimization: offline run, version trail and redacted audit ---
  // An empty sample set keeps the mock evaluation deterministic (no adoption), so the
  // browser flow exercises the API/engine without mutating the experience library.
  const harnessStatus = await fetchJson('/api/harness/status');
  const harnessExperience = await fetchJson('/api/harness/experience');
  if (harnessStatus.status !== 200 || harnessStatus.body?.enabled !== true) {
    fail('harness subsystem is not enabled: ' + harnessStatus.status);
  }
  if (!Array.isArray(harnessStatus.body?.versions) || !Array.isArray(harnessExperience.body?.entries)) {
    fail('harness status and experience endpoints did not return arrays');
  }
  mark('harness status and read-only endpoints respond in-browser');

  const optimizeResponse = await page.request.post(base + '/api/harness/optimize', {
    data: {
      task_id: 'e2e-harness-task',
      category: 'ops',
      samples: [],
      k: 1,
      mode: 'parallel',
      rounds: 1,
    },
  });
  const optimized = await optimizeResponse.json();
  if (optimizeResponse.status() !== 200 || typeof optimized?.run_id !== 'string') {
    fail('harness optimize failed: ' + optimizeResponse.status());
  }
  mark('browser-triggered harness optimization completed');

  const runRecord = await fetchJson('/api/harness/runs/' + encodeURIComponent(optimized.run_id));
  if (runRecord.status !== 200 || !Array.isArray(runRecord.body?.rounds) || runRecord.body.rounds.length !== 1) {
    fail('harness run record missing one round');
  }
  if (typeof runRecord.body?.base_version !== 'string' || typeof runRecord.body?.final_version !== 'string') {
    fail('harness run record missing version trail');
  }
  mark('harness run lookup exposes base and final versions');

  const promoteResponse = await page.request.post(
    base + '/api/harness/versions/' + encodeURIComponent(runRecord.body.base_version) + '/promote'
  );
  const promoted = await promoteResponse.json();
  if (promoteResponse.status() !== 200 || promoted?.version !== runRecord.body.base_version) {
    fail('harness version promotion failed: ' + promoteResponse.status());
  }
  mark('manual harness version promotion accepted with session');

  const harnessAudit = await fetchJson('/api/audit?limit=200');
  const harnessEvents = (harnessAudit.body?.events ?? []).filter(e => e.layer === 'harness');
  if (!harnessEvents.some(e => e.action === 'base') || !harnessEvents.some(e => e.action === 'compose')) {
    fail('harness audit trail missing base or compose events');
  }
  const harnessAuditBlob = JSON.stringify(harnessEvents);
  if (harnessAuditBlob.includes('Bearer ') || harnessAuditBlob.includes('eyJ')) {
    fail('harness audit leaked a raw token');
  }
  mark('harness optimization wrote redacted audit events');

  // --- negative network path: removing the allow-listed peer fails the first gate ---
  const beforeRemoval = await fetchJson('/api/status');
  const realTunnel = beforeRemoval.body?.network?.e2e_encrypted === true;
  await page.getByRole('button', { name: 'Remove allow-listed peer' }).click();
  await page.waitForSelector('text=Removed peer', { timeout: 15000 });
  await submit('Collect one internal resource metrics snapshot');
  if (realTunnel) {
    // With a real tailcat serve --allow=none the handshake is refused before
    // mcp.guard sees the request, so the UI observes an unreachable MCP instead.
    await expectText('MCP_UNREACHABLE');
    mark('network gate rejected request at the tailcat handshake');
  } else {
    await expectText('PEER_NOT_ALLOWED');
    await expectGate('deny');
    mark('network gate rejected request with PEER_NOT_ALLOWED');
  }

  // --- audit page: the static two-gate quadrant matrix ---
  await page.getByRole('button', { name: 'Auth & audit' }).click();
  await page.waitForSelector('text=Two-gate quadrants', { timeout: 15000 });
  const quadrantTable = page
    .locator('section')
    .filter({ hasText: 'Two-gate quadrants' })
    .first()
    .locator('table tbody tr');
  const quadrantRows = await quadrantTable.count();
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
