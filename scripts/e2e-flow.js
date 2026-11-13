async page => {
  const base = '__E2E_BASE__';
  const checks = [];
  const mark = name => checks.push(name);
  const fail = name => {
    throw new Error('E2E_FAIL ' + name);
  };

  await page.goto(base, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=链路控制台', { timeout: 20000 });
  if ((await page.title()).indexOf('Loop') < 0) fail('页面标题不含 Loop');
  mark('控制台加载');

  await page.getByRole('link', { name: '发起授权' }).click();
  await page.waitForSelector('text=已授权', { timeout: 25000 });
  mark('OAuth 授权完成');

  const input = page.locator('input[aria-label="意图输入"]');
  await input.fill('采集一次内部资源指标快照');
  await input.press('Enter');
  await page.waitForSelector('text=资源指标', { timeout: 25000 });
  mark('A2UI 流式渲染资源指标');

  await page.getByRole('button', { name: '重新采集' }).click();
  await page.waitForSelector('text=已通过隧道与双门校验', { timeout: 25000 });
  mark('交互回传触发下一轮');

  await page.getByRole('button', { name: '授权与审计' }).click();
  await page.waitForSelector('text=双校验四象限', { timeout: 15000 });
  const quadrantRows = await page.locator('table tbody tr').count();
  if (quadrantRows !== 4) fail('四象限行数应为 4，实际 ' + quadrantRows);
  mark('审计页四象限矩阵');

  await page.getByRole('button', { name: '撤销令牌' }).click();
  await page.waitForSelector('text=令牌已撤销', { timeout: 15000 });
  mark('撤销成功提示');

  await page.getByRole('button', { name: '链路控制台' }).click();
  await page.waitForSelector('text=当前会话没有可用令牌', { timeout: 20000 });
  mark('撤销后 UI 失去授权');

  const status = await page.evaluate(async () => {
    const response = await fetch('/api/status', { credentials: 'include' });
    return response.json();
  });
  if (!status.auth.revoked) fail('后端 status.auth.revoked 未置为 true');
  mark('后端状态 revoked=true');

  return 'E2E_PASS ' + checks.length + ' 项：' + checks.join(' / ');
}
