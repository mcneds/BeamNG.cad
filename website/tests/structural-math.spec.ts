import { test, expect } from '@playwright/test';

const lessons = [
  ['methods/cst-membrane', 'membrane'],
  ['methods/mitc3-shell', 'shell'],
  ['solvers/cad-reference', 'cad-reference'],
  ['solvers/graph-response', 'graph-response'],
  ['solvers/static-condensation', 'condensation'],
  ['solvers/modal-analysis', 'modal'],
] as const;

for (const [route, kind] of lessons) {
  test(`${kind} shows verified figures, readable mathematics and usable controls`, async ({ page }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(`/math/${route}/`);
    const figure = page.locator(`[data-structural-figure="${kind}"]`);
    await expect(figure.getByRole('img')).toBeVisible();
    await expect(page.locator('.katex').first()).toBeVisible();
    const choices = figure.locator('button[data-state]');
    for (let i = 0; i < await choices.count(); i++) {
      await choices.nth(i).click();
      await expect(choices.nth(i)).toHaveAttribute('aria-pressed', 'true');
      await expect(figure.locator('cad-structural-math')).toHaveAttribute('data-state', String(i));
      await expect(figure.locator('[data-structural-observation]')).not.toBeEmpty();
    }
    for (const theme of ['light', 'dark']) {
      await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      const renderedLabelSize = await figure.locator('svg text').first().evaluate(element => {
        const svg = (element as SVGTextElement).ownerSVGElement!;
        return parseFloat(getComputedStyle(element).fontSize) * svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      });
      expect(renderedLabelSize).toBeGreaterThanOrEqual(13.9);
      await figure.screenshot({ path: testInfo.outputPath(`${kind}-${theme}.png`), style: 'header { visibility: hidden !important; }' });
    }
    expect(errors).toEqual([]);
  });
}

test('a condensed sheet has a useful solved state without JavaScript', async ({ browser }, testInfo) => {
  const context = await browser.newContext({ baseURL: testInfo.project.use.baseURL, javaScriptEnabled: false, viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await page.goto('/math/solvers/static-condensation/');
  const figure = page.locator('[data-structural-figure="condensation"]');
  await expect(figure.getByRole('img')).toBeVisible();
  await expect(figure.locator('[data-structural-observation]')).toContainText('0.794574 J');
  await expect(figure.locator('[data-structural-observation]')).toContainText('0.050 mm');
  await expect(figure.locator('button').first()).toBeDisabled();
  await figure.screenshot({ path: testInfo.outputPath('condensation-no-javascript.png') });
  await context.close();
});
