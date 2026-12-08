import { test, expect } from '@playwright/test';
import { modelMethods } from '../src/lib/physical-model-catalog';

const chapters = [
  'methods/alpha-wrapping', 'methods/timoshenko', 'methods/cst-membrane',
  'methods/mitc3-shell', 'methods/virtual-work', 'methods/kinetic-energy',
  'methods/parallel-axis', 'methods/compact-tire', 'methods/tabulated-tire',
  'solvers/cad-reference', 'solvers/graph-response', 'solvers/static-condensation',
  'solvers/modal-analysis', 'solvers/linkage-constraints',
  'solvers/reduced-vehicle', 'solvers/calibration-fitting',
];
const figures = '[data-structural-figure], [data-dynamics-figure], [data-model-figure], .engineering-explorer';

test('all twelve contributor methods lead to dedicated chapters', async ({ page }) => {
  await page.goto('/math/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Understanding the math');
  await expect(page.locator('[data-method-index] tbody tr')).toHaveCount(12);
  const destinations = new Set(modelMethods.map(method => method.chapter.href));
  expect(destinations.size).toBe(12);
  for (const method of modelMethods) {
    await expect(page.locator('[data-method="' + method.id + '"] a')).toHaveAttribute('href', method.chapter.href);
  }
  await expect(page.locator('[data-model-figure="beam-calibration"]')).toHaveCount(0);
});

test('setup guides lead to the math section through the production sidebar', async ({ page, isMobile }) => {
  await page.goto('/guides/frame/');
  if (isMobile) await page.getByRole('button', { name: 'Menu', exact: true }).click();
  const sidebar = page.locator('#starlight__sidebar');
  const section = sidebar.locator('summary').filter({ hasText: 'Understanding the math' });
  if (!(await section.evaluate(node => node.parentElement?.hasAttribute('open')))) await section.click();
  await sidebar.locator('a[href="/math/"]').click();
  await expect(page).toHaveURL(/\/math\/$/);
});

test('production search finds the dedicated beam chapter', async ({ page }) => {
  await page.goto('/math/');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Search', exact: true });
  await dialog.getByRole('textbox').fill('Timoshenko');
  const result = dialog.locator('a[href*="/math/methods/timoshenko/"]').first();
  await expect(result).toBeVisible({ timeout: 20000 });
  await result.click();
  await expect(page).toHaveURL(/\/math\/methods\/timoshenko\//);
});

test('complete chapters render formulas, code links and readable figures in both themes', async ({ page }, testInfo) => {
  test.setTimeout(180000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const chapter of chapters) {
    await page.goto('/math/' + chapter + '/');
    await expect(page.locator('h1')).toBeVisible();
    expect(await page.locator('.sl-markdown-content .katex').count(), chapter + ': rendered equations').toBeGreaterThan(0);
    expect(await page.locator('.sl-markdown-content math').count(), chapter + ': accessible mathematics').toBeGreaterThan(0);
    await expect(page.locator('.katex-error')).toHaveCount(0);
    const sourceLinks = page.locator('.sl-markdown-content a[href*="github.com/mcneds/BeamNG.cad/blob/"]');
    expect(await sourceLinks.count(), chapter + ': implementation source').toBeGreaterThan(0);
    const figure = page.locator(figures).first();
    await expect(figure).toBeVisible();
    for (const theme of ['light', 'dark']) {
      await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
      await page.evaluate(() => document.fonts.ready);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), chapter + '/' + theme).toBe(true);
      const unreadable = await figure.locator('svg text').evaluateAll(nodes => nodes.filter(node => {
        const style = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return box.width > 0 && box.height > 0 && (
          style.fill === 'none' || style.fill === 'transparent' ||
          (document.documentElement.dataset.theme === 'dark' && /^(?:rgb\(0, 0, 0\)|#000000|black)$/.test(style.fill))
        );
      }).map(node => node.textContent));
      expect(unreadable, chapter + '/' + theme + ': invisible or default-black SVG labels').toEqual([]);
      await figure.screenshot({ path: testInfo.outputPath(chapter.replace('/', '-') + '-' + theme + '.png'), style: 'header { visibility: hidden !important; }' });
    }
  }
  expect(errors).toEqual([]);
});

test('math, diagrams and source links remain useful without JavaScript', async ({ browser, baseURL }) => {
  test.setTimeout(90000);
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL, viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  try {
    for (const chapter of chapters) {
      await page.goto('/math/' + chapter + '/');
      await expect(page.locator('.sl-markdown-content .katex').first()).toBeVisible();
      await expect(page.locator(figures).first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), chapter).toBe(true);
      await expect(page.locator('.sl-markdown-content a[href*="github.com/mcneds/BeamNG.cad/blob/"]:visible').first()).toBeVisible();
    }
  } finally { await context.close(); }
});

test('a membrane control changes the solved strain state and keeps it labelled', async ({ page }) => {
  await page.goto('/math/methods/cst-membrane/');
  const figure = page.locator('[data-structural-figure="membrane"]');
  const controls = figure.locator('button[data-state]');
  await expect(controls.first()).toBeEnabled();
  const initial = await figure.locator('[data-structural-observation]').textContent();
  await controls.first().click();
  await expect(controls.first()).toHaveAttribute('aria-pressed', 'true');
  expect(await figure.locator('[data-structural-observation]').textContent()).not.toBe(initial);
  await expect(figure.locator('svg')).toHaveAttribute('role', 'img');
});

test('virtual work responds to an inward mount while preserving prescribed wheel travel', async ({ page }, testInfo) => {
  await page.goto('/math/methods/virtual-work/');
  const figure = page.locator('[data-dynamics-figure="virtual-work"]');
  const mount = figure.locator('[data-control="mount"]');
  const travel = figure.locator('[data-control="travel"]');
  await expect(mount).toBeEnabled();
  const initial = await figure.locator('[data-dynamics-observation]').textContent();
  await mount.focus();
  await mount.press('Home');
  await expect(travel).toHaveValue('0');
  expect(await figure.locator('[data-dynamics-observation]').textContent()).not.toBe(initial);
  await expect(mount).toBeFocused();
  await travel.press('End');
  await figure.screenshot({ path: testInfo.outputPath('virtual-work-extreme.png'), style: 'header { visibility: hidden !important; }' });
});

test('moving an inertia axis changes the result while a common translation preserves it', async ({ page }, testInfo) => {
  await page.goto('/math/methods/parallel-axis/');
  const figure = page.locator('[data-dynamics-figure="parallel-axis"]');
  const readout = figure.locator('.dm-readouts div').filter({ hasText: 'Assembly about chosen axis' });
  const initial = await readout.textContent();
  const axis = figure.locator('[data-control="axis"]');
  await expect(axis).toBeEnabled();
  await axis.focus();
  await axis.press('End');
  expect(await readout.textContent()).not.toBe(initial);
  const moved = await readout.textContent();
  const translate = figure.locator('[data-control="translation"]');
  await translate.focus();
  await translate.press('End');
  // The chosen-axis and COM positions are shown separately in the diagram.
  expect(await readout.textContent()).toBe(moved);
  await figure.screenshot({ path: testInfo.outputPath('parallel-axis-extreme.png'), style: 'header { visibility: hidden !important; }' });
});
