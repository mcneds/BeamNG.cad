import {test, expect} from '@playwright/test';

test('flex fixture keeps its native view, loads on request and releases graphics on collapse', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'gpu', {value: undefined, configurable: true}));
  await page.goto('/guides/calibration/');
  const panel = page.locator('details[data-doc-evidence="fixture-review"]');
  const summary = panel.locator('summary');
  await summary.focus();
  await page.keyboard.press('Enter');
  const view = panel.locator('fixture-example');
  await expect(view.locator('[data-fallback] img')).toBeVisible();
  for (const id of ['sh0037','sh0013','sh0047','sh0023']) await expect(view).toContainText(id);
  for (const id of ['sp01r','sp01l']) {
    await expect(view.getByRole('row').filter({hasText:id}).locator('td')).toHaveText(['0','0','-0.5']);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  await view.getByRole('button').click();
  await expect(view).toHaveAttribute('data-backend','WebGL2',{timeout:45000});
  await expect(view.locator('canvas')).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Home');
  await summary.focus();
  await page.keyboard.press('Enter');
  await expect(view.locator('canvas')).toHaveCount(0);
});

test('native fixture and load fractions are readable without JavaScript', async ({browser, baseURL}) => {
  const page = await browser.newPage({javaScriptEnabled:false,baseURL});
  try {
    await page.goto('/guides/calibration/');
    const panel = page.locator('details[data-doc-evidence="fixture-review"]');
    await panel.locator('summary').click();
    await expect(panel.locator('img')).toBeVisible();
    await expect(panel.getByRole('row').filter({hasText:'sp01r'})).toContainText('-0.5');
  } finally { await page.close(); }
});
