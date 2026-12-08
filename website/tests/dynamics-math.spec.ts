import { test, expect, type Locator } from '@playwright/test';

const pages = {
  'virtual-work': 'methods', 'kinetic-energy': 'methods', 'parallel-axis': 'methods',
  'compact-tire': 'methods', 'tabulated-tire': 'methods',
  'linkage-constraints': 'solvers', 'reduced-vehicle': 'solvers',
};

async function expectFittingScene(figure: Locator, name: string) {
  const layout = await figure.evaluate(element => {
    const boxes = [element, ...element.querySelectorAll('.dm-canvas, .dm-panels, .dm-panel, .dm-controls, .dm-readouts')];
    const overflow = boxes.filter(box => box.scrollWidth > box.clientWidth + 1).map(box => box.className);
    const labels = [...element.querySelectorAll<SVGTextElement>('svg text')].map(text => {
      const matrix = text.getScreenCTM()!;
      return parseFloat(getComputedStyle(text).fontSize) * Math.hypot(matrix.c, matrix.d);
    });
    const clipped = [...element.querySelectorAll('svg')].filter(svg => {
      const box = svg.getBBox(), view = svg.viewBox.baseVal;
      return box.x < view.x - .5 || box.y < view.y - .5
        || box.x + box.width > view.x + view.width + .5 || box.y + box.height > view.y + view.height + .5;
    }).map(svg => svg.getAttribute('aria-label'));
    return { overflow, clipped, minimumLabel: Math.min(...labels) };
  });
  expect(layout.overflow, `${name}: figure and panel overflow`).toEqual([]);
  expect(layout.clipped, `${name}: content outside an SVG viewBox`).toEqual([]);
  expect(layout.minimumLabel, `${name}: every rendered SVG label`).toBeGreaterThanOrEqual(12);
  await expect(figure.locator('.dm-canvas')).not.toHaveAttribute('tabindex');
}

test('dynamics chapters fit a narrow desktop article and phone screens in both themes', async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const sizes = testInfo.project.name === 'desktop'
    ? [{ width: 1440, article: 750 }, { width: 1440, article: 550 }]
    : [{ width: 390, article: undefined }, { width: 320, article: undefined }];
  for (const { width, article } of sizes) {
    await page.setViewportSize({ width, height: 1000 });
    for (const theme of ['light', 'dark']) {
      for (const [slug, group] of Object.entries(pages)) {
        await page.goto(`/math/${group}/${slug}/`);
        await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
        const figure = page.locator(`[data-dynamics-figure="${slug}"]`);
        // Reproduce the article width alongside the desktop navigation sidebar.
        if (article) await figure.evaluate((element, size) => element.style.maxWidth = `${size}px`, article);
        await expect(figure.locator('cad-dynamics-math')).toHaveAttribute('data-ready', 'true');
        expect(await page.locator('.katex').count(), slug).toBeGreaterThan(5);
        await expect(page.locator('.katex-error')).toHaveCount(0);
        await expect(figure.getByRole('img').first()).toBeVisible();
        await expect(figure.locator('.dm-readouts dt').first()).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), slug).toBe(true);
        await expectFittingScene(figure, `${slug} at ${article ?? width}px`);
        if (slug === 'compact-tire' || slug === 'tabulated-tire') await expect(figure.getByRole('img')).toHaveCount(2);
        await figure.screenshot({ path: testInfo.outputPath(`${slug}-${theme}-${article ?? width}.png`),
          style: 'header, mobile-starlight-toc, .sl-menu-button { visibility: hidden !important; }' });
      }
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
  await page.getByRole('slider', { name: /Prescribed wheel lift/ }).press('End');
  await expectFittingScene(figure, 'raised arm at inward mount');
  await mount.press('End');
  await expectFittingScene(figure, 'raised arm at outward mount');
  await page.goto('/math/methods/kinetic-energy/');
  await page.getByRole('slider').press('End');
  await expectFittingScene(figure, 'maximum kinetic-energy bars');
  await page.goto('/math/methods/parallel-axis/');
  await page.getByRole('slider', { name: /Chosen axis/ }).press('End');
  await page.getByRole('slider', { name: /Translate assembly/ }).press('End');
  await expectFittingScene(figure, 'axis and assembly at maximum translation');
  await page.goto('/math/methods/tabulated-tire/');
  await page.getByRole('slider', { name: /Actual normal load/ }).press('End');
  await page.getByRole('slider', { name: /Forward speed magnitude/ }).press('End');
  await expect(figure).toContainText('At boundary; actual N still used');
  await expect(figure).toContainText('100.0% weight');
  await expectFittingScene(figure, 'boundary table weights');
  await page.goto('/math/solvers/reduced-vehicle/');
  for (const channel of ['0', '1', '2', '3']) {
    await page.getByRole('combobox', { name: 'Trace to inspect' }).selectOption(channel);
    await expectFittingScene(figure, `reduced trace channel ${channel}`);
  }
  await expect(figure.getByRole('img').last()).toHaveAttribute('aria-label', /normal load/);
  await page.getByRole('slider', { name: /Saved simulation time/ }).press('End');
  await expect(figure).toContainText('2.00 s');
  await expect(figure).toContainText('not a prediction or validation of Mochi');
});

test('all seven dynamics lessons keep fitting figures, outputs and scope without JavaScript', async ({ browser, baseURL }) => {
  test.setTimeout(60_000);
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL, viewport: { width: 390, height: 844 } });
  try {
    const page = await context.newPage();
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      for (const [slug, group] of Object.entries(pages)) {
        await page.goto(`/math/${group}/${slug}/`);
        const figure = page.locator(`[data-dynamics-figure="${slug}"]`);
        await expect(figure.getByRole('img').first()).toBeVisible();
        await expect(figure.locator('noscript')).toBeVisible();
        await expect(figure.getByRole('slider').first()).toBeDisabled();
        expect(await figure.locator('.dm-readouts dd').count()).toBeGreaterThanOrEqual(4);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
        await expectFittingScene(figure, `${slug} without JavaScript at ${width}px`);
      }
    }
  } finally { await context.close(); }
});
