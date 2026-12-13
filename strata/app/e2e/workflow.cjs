const { chromium } = require('playwright');
const SHOTS = process.env.SHOTS || 'e2e-shots';
const MUSIC = process.env.DEMO_MUSIC;
if (!MUSIC) { console.error('Set DEMO_MUSIC to a folder of audio (see engine/tools/make_demo_library.py)'); process.exit(2); }
require('fs').mkdirSync(SHOTS, { recursive: true });
const BASE = process.env.APP_URL || 'http://127.0.0.1:4173/?engine=http://127.0.0.1:8765&token=dev';
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push('PAGEERROR ' + e.message));
  const step = async (name, fn) => { try { await fn(); console.log('ok  ', name); } catch (e) { console.log('FAIL', name, e.message.split('\n')[0]); await page.screenshot({ path: `${SHOTS}/fail-${name}.png` }); } };

  await page.goto(BASE + '#/dashboard');
  await step('dashboard-empty', async () => { await page.getByText('Point STRATA at your music').waitFor(); await page.screenshot({ path: `${SHOTS}/01-dashboard-empty.png` }); });
  await step('add-folder', async () => {
    await page.keyboard.press('g'); await page.keyboard.press(',');
    await page.getByLabel('Folder path').fill(MUSIC);
    await page.getByRole('button', { name: 'Add path' }).click();
    await page.getByText('Analysing', { exact: false }).first().waitFor({ timeout: 20000 });
    await page.screenshot({ path: `${SHOTS}/02-settings-analysing.png` });
  });
  await step('analysis-complete', async () => {
    await page.getByText(/Last job: analyze done/).waitFor({ timeout: 240000 });
  });
  await step('dashboard', async () => {
    await page.keyboard.press('g'); await page.keyboard.press('d');
    await page.getByText('Tempo distribution').waitFor();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/03-dashboard.png` });
  });
  await step('library', async () => {
    await page.keyboard.press('g'); await page.keyboard.press('l');
    await page.getByRole('grid', { name: 'Tracks' }).waitFor();
    await page.locator('.tbody').focus();
    await page.keyboard.press('j'); await page.keyboard.press('j');
    await page.getByText('Similar & compatible').waitFor();
    await page.locator('.list .li').first().click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${SHOTS}/04-library.png` });
    const rows = await page.locator('.trow').count();
    if (rows !== 16) throw new Error('expected 16 rows, got ' + rows);
  });
  await step('library-search-sort', async () => {
    await page.keyboard.press('Escape');
    await page.keyboard.press('/');
    await page.keyboard.type('kessler');
    await page.waitForTimeout(500);
    const rows = await page.locator('.trow').count();
    if (rows !== 2) throw new Error('search rows ' + rows);
    await page.getByPlaceholder('Title, artist, album, genre, label').fill('');
    await page.getByRole('button', { name: 'BPM' }).click(); await page.waitForTimeout(400);
  });
  await step('track-analysis', async () => {
    await page.locator('.tbody').focus();
    await page.keyboard.press('Home');
    await page.keyboard.press('Enter');
    await page.getByText('Measured').first().waitFor();
    await page.locator('.wave canvas').first().waitFor({ timeout: 10000 });
    await page.waitForTimeout(1200);
    await page.getByRole('button', { name: 'Play' }).click(); await page.waitForTimeout(2500); const err = await page.locator('.banner.error').count(); if (err) throw new Error('playback error'); await page.screenshot({ path: `${SHOTS}/05-analysis.png` });
    await page.locator('.main').evaluate(el => el.scrollTo(0, 480));
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/06-analysis-profile.png` });
  });
  await step('override-profile', async () => {
    const slider = page.locator('#prof-darkness');
    await slider.focus();
    for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(800);
    const tag = await page.locator('.prof-row.user-set').count();
    if (tag < 1) throw new Error('override not applied');
    await page.getByRole('button', { name: 'Correct' }).first().click();
    await page.getByLabel('Correct BPM').fill('121.5');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(600);
    const txt = await page.locator('.metric.big').first().innerText();
    if (!txt.includes('121.5')) throw new Error('bpm override missing: ' + txt);
  });
  await step('compare', async () => {
    await page.getByRole('button', { name: 'Compare', exact: true }).click();
    await page.getByLabel('Find a track').fill('Orlov');
    await page.waitForTimeout(500);
    await page.locator('.picker-results button').first().click();
    await page.getByText('Transition A → B').waitFor();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${SHOTS}/07-compare.png` });
  });
  await step('composer', async () => {
    await page.keyboard.press('g'); await page.keyboard.press('s');
    await page.getByLabel('Duration (min)').fill('16');
    await page.getByRole('button', { name: 'Warm-up' }).click();
    await page.getByRole('button', { name: 'Generate set' }).click();
    await page.locator('#seq-0').waitFor();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${SHOTS}/08-composer.png` });
  });
  await step('composer-lock-regenerate', async () => {
    const before = await page.locator('.li .t').allInnerTexts();
    await page.locator('#seq-1').focus(); await page.keyboard.press('l');
    await page.locator('#seq-2').click(); await page.locator('#seq-4').click({ modifiers: ['Shift'] });
    await page.getByRole('button', { name: /Regenerate 3–5/ }).click();
    await page.waitForTimeout(1200);
    const after = await page.locator('.li .t').allInnerTexts();
    if (after[0] !== before[0] || after[1] !== before[1]) throw new Error('context changed');
    if (JSON.stringify(after.slice(2,5)) === JSON.stringify(before.slice(2,5))) throw new Error('section unchanged');
    await page.locator('#seq-3').focus(); await page.keyboard.press('Alt+ArrowUp');
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/09-composer-edited.png` });
  });
  await step('save-and-export', async () => {
    await page.getByPlaceholder('Untitled set').fill('Warehouse warm-up');
    await page.getByRole('button', { name: 'Save set' }).click();
    await page.getByRole('button', { name: 'Open in Saved Sets' }).click();
    await page.getByRole('button', { name: 'Export CSV' }).waitFor();
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export M3U8' }).click()]);
    const p = await dl.path(); const fs = require('fs'); const body = fs.readFileSync(p, 'utf8');
    if (!body.startsWith('#EXTM3U') || dl.suggestedFilename() !== 'Warehouse warm-up.m3u8') throw new Error('bad m3u ' + dl.suggestedFilename());
    await page.screenshot({ path: `${SHOTS}/10-saved-sets.png` });
  });
  await step('settings', async () => {
    await page.keyboard.press('g'); await page.keyboard.press(',');
    await page.getByText('Transition scoring weights').waitFor();
    await page.screenshot({ path: `${SHOTS}/11-settings.png` });
  });
  console.log('console errors:', errors.length ? errors : 'none');
  await browser.close();
})();
