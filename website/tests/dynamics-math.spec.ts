import { test, expect } from '@playwright/test';

const pages = {
  'virtual-work': 'methods', 'kinetic-energy': 'methods', 'parallel-axis': 'methods',
  'compact-tire': 'methods', 'tabulated-tire': 'methods',
  'linkage-constraints': 'solvers', 'reduced-vehicle': 'solvers',
};

test('dynamics chapters render equations, useful figures and readable mobile fallbacks in both themes', async ({ page }, testInfo) => {
  test.setTimeout(60_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const theme of ['light', 'dark']) {
    for (const [slug, group] of Object.entries(pages)) {
      await page.goto(`/math/${group}/${slug}/`);
      await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
      const figure = page.locator(`[data-dynamics-figure="${slug}"]`);
      await expect(figure.locator('cad-dynamics-math')).toHaveAttribute('data-ready', 'true');
      expect(await page.locator('.katex').count(), slug).toBeGreaterThan(5);
      await expect(page.locator('.katex-error')).toHaveCount(0);
      await expect(figure.getByRole('img').first()).toBeVisible();
      await expect(figure.locator('.dm-readouts dt').first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), slug).toBe(true);
      const labelSize = await figure.locator('svg text').first().evaluate(element => {
        const svg = element.closest('svg')!;
        return parseFloat(getComputedStyle(element).fontSize) * svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      });
      expect(labelSize, `${slug} SVG label size`).toBeGreaterThanOrEqual(12);
      await figure.screenshot({ path: testInfo.outputPath(`${slug}-${theme}.png`), style: 'header { visibility: hidden !important; }' });
    }
  }
  expect(errors).toEqual([]);
});

test('suspension mount, tire boundary blend and stored trace controls change the intended quantities', async ({ page }) => {
  await page.goto('/math/methods/virtual-work/');
  const figure = page.locator('[data-dynamics-figure]');
  await expect(figure).toContainText('125.0 N');
  const mount = page.getByRole('slider', { name: /Spring position from pivot/ });
  await mount.focus();
  await mount.press('Home');
  await mount.press('ArrowRight');
  await mount.press('ArrowRight');
  await expect(figure).toContainText('250.0 N');
  await page.goto('/math/methods/tabulated-tire/');
  await page.getByRole('slider', { name: /Actual normal load/ }).press('End');
  await page.getByRole('slider', { name: /Forward speed magnitude/ }).press('End');
  await expect(figure).toContainText('At boundary; actual N still used');
  await expect(figure).toContainText('100.0% weight');
  await page.goto('/math/solvers/reduced-vehicle/');
  await page.getByRole('combobox', { name: 'Trace to inspect' }).selectOption('3');
  await expect(figure.getByRole('img').last()).toHaveAttribute('aria-label', /normal load/);
  await page.getByRole('slider', { name: /Saved simulation time/ }).press('End');
  await expect(figure).toContainText('2.00 s');
  await expect(figure).toContainText('not a prediction or validation of Mochi');
});

test('all seven dynamics lessons keep their figures, outputs and scope without JavaScript', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL, viewport: { width: 390, height: 844 } });
  try {
    const page = await context.newPage();
    for (const [slug, group] of Object.entries(pages)) {
      await page.goto(`/math/${group}/${slug}/`);
      const figure = page.locator(`[data-dynamics-figure="${slug}"]`);
      await expect(figure.getByRole('img').first()).toBeVisible();
      await expect(figure.locator('noscript')).toBeVisible();
      await expect(figure.getByRole('slider').first()).toBeDisabled();
      expect(await figure.locator('.dm-readouts dd').count()).toBeGreaterThanOrEqual(4);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    }
  } finally { await context.close(); }
});
