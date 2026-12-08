import { test, expect, type Locator } from '@playwright/test';

async function expectCompleteFigure(figure: Locator) {
  const layout = await figure.evaluate(element => {
    const containers = [element, ...element.querySelectorAll('[data-structural-scene], .structural-panels, .structural-panel')];
    const overflow = containers.filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.className || node.tagName);
    const smallLabels = [...element.querySelectorAll<SVGTextElement>('svg text')].flatMap(label => {
      const matrix = label.getScreenCTM()!;
      const size = parseFloat(getComputedStyle(label).fontSize) * Math.hypot(matrix.a, matrix.b);
      return size < 12 ? [{ text: label.textContent, size }] : [];
    });
    const clipped = [...element.querySelectorAll('svg')].flatMap(svg => {
      const box = svg.getBBox(), view = svg.viewBox.baseVal;
      return box.x < view.x - 1 || box.y < view.y - 1 || box.x + box.width > view.x + view.width + 1 || box.y + box.height > view.y + view.height + 1
        ? [{ label: svg.getAttribute('aria-label'), box: [box.x, box.y, box.width, box.height], view: [view.x, view.y, view.width, view.height] }] : [];
    });
    return { overflow, smallLabels, clipped };
  });
  expect(layout).toEqual({ overflow: [], smallLabels: [], clipped: [] });
}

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
    await expect(figure.getByRole('img').first()).toBeVisible();
    await expect(page.locator('.katex').first()).toBeVisible();
    const widths = testInfo.project.name === 'mobile' ? [390, 320] : [750, 550];
    for (const width of widths) {
      if (testInfo.project.name === 'mobile') await page.setViewportSize({ width, height: 844 });
      else await figure.evaluate((element, value) => (element as HTMLElement).style.maxWidth = `${value}px`, width);
      const choices = figure.locator('button[data-state]');
      for (let i = 0; i < await choices.count(); i++) {
        await choices.nth(i).click();
        await expect(choices.nth(i)).toHaveAttribute('aria-pressed', 'true');
        await expect(figure.locator('cad-structural-math')).toHaveAttribute('data-state', String(i));
        await expect(figure.locator('[data-structural-observation]')).not.toBeEmpty();
        await expectCompleteFigure(figure);
      }
      for (const theme of ['light', 'dark']) {
        await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
        await expectCompleteFigure(figure);
        await figure.screenshot({ path: testInfo.outputPath(`${kind}-${width}-${theme}.png`), style: 'header, mobile-starlight-toc, .sl-menu-button { visibility: hidden !important; }' });
      }
    }
    expect(errors).toEqual([]);
  });
}

test('a condensed sheet has a useful solved state without JavaScript', async ({ browser }, testInfo) => {
  const context = await browser.newContext({ baseURL: testInfo.project.use.baseURL, javaScriptEnabled: false, viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await page.goto('/math/solvers/static-condensation/');
  const figure = page.locator('[data-structural-figure="condensation"]');
  await expect(figure.getByRole('img').first()).toBeVisible();
  await expect(figure.locator('[data-structural-observation]')).toContainText('0.794574 J');
  await expect(figure.locator('[data-structural-observation]')).toContainText('0.050 mm');
  await expect(figure.locator('button').first()).toBeDisabled();
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await expectCompleteFigure(figure);
    await figure.screenshot({ path: testInfo.outputPath(`condensation-no-javascript-${width}.png`), style: 'header, mobile-starlight-toc, .sl-menu-button { visibility: hidden !important; }' });
  }
  await context.close();
});
