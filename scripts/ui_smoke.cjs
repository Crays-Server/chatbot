// Optional development check: install Playwright separately, never in runtime.
const {chromium} = require(process.env.OMTC_PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');

(async () => {
  const base = process.env.OMTC_UI_URL || 'http://127.0.0.1:18000';
  assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'UI smoke uses only local test instances');
  let browser;
  try { browser = await chromium.launch({channel: 'chrome', headless: true}); }
  catch { browser = await chromium.launch({channel: 'msedge', headless: true}); }
  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const report = {provider: 'development-extractive', errors};
  try {
    await page.goto(base, {waitUntil: 'networkidle'});
    await page.locator('#identity-status').filter({hasText: 'Signed in'}).waitFor();
    await page.locator('#message').fill('2026-10-23 thithi');
    const calendarResponse = page.waitForResponse(response => response.url().endsWith('/api/chat'));
    await page.locator('#send').click();
    assert.equal((await (await calendarResponse).json()).intent, 'thithi');
    await page.locator('#knowledge-panel summary').click();
    await page.locator('#document-title').fill('Browser validation literature');
    await page.locator('#document-file').setInputFiles({name: 'literature.txt', mimeType: 'text/plain',
      buffer: Buffer.from('தமிழ் இலக்கியம் வளமான மரபைக் கொண்டுள்ளது. Tamil literature has a classical tradition.', 'utf8')});
    await page.locator('#document-form button').click();
    await page.locator('#document-list li').filter({hasText: 'READY'}).first().waitFor({timeout: 30000});
    await page.locator('#message').fill('Explain Tamil literature');
    const knowledgeResponse = page.waitForResponse(response => response.url().endsWith('/api/chat'));
    await page.locator('#send').click();
    const knowledge = await (await knowledgeResponse).json();
    assert.equal(knowledge.status, 'ok');
    assert(knowledge.citations.length > 0);
    await page.locator('.citations button').first().waitFor();
    await page.locator('#messages').evaluate(el => el.scrollTo({top: el.scrollHeight, behavior: 'instant'}));
    const downloading = page.waitForEvent('download');
    await page.locator('.citations button').first().click();
    const stream = await (await downloading).createReadStream();
    const parts = [];
    for await (const part of stream) parts.push(part);
    assert(Buffer.concat(parts).toString('utf8').includes('Tamil literature has a classical tradition.'));
    report.calendar = 'passed';
    report.upload = 'READY';
    report.citations = knowledge.citations.length;
    report.sourceDownload = 'passed';
    fs.mkdirSync('reports/enterprise', {recursive: true});
    await page.screenshot({path: 'reports/enterprise/ui-desktop.png', fullPage: true});
    await page.setViewportSize({width: 390, height: 844});
    await page.locator('#messages').evaluate(el => el.scrollTo({top: el.scrollHeight, behavior: 'instant'}));
    report.mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    assert.equal(report.mobileOverflow, false);
    await page.screenshot({path: 'reports/enterprise/ui-mobile.png', fullPage: true});
    assert.deepEqual(errors, []);
    fs.writeFileSync('reports/enterprise/ui-smoke.json', JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report));
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
