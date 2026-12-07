import {test, expect} from '@playwright/test';

test('changes the hull while retaining one viewport and releases it on collapse', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(navigator,'gpu',{value:undefined}));
  await page.goto('/guides/frame/#hull-comparison');
  const example = page.locator('#hull-comparison');
  await example.locator('summary').click();
  await expect(example.locator('figcaption')).toHaveText(['Live estimate','Prepared hull']);
  await expect(example.locator('figure').first().locator('img')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1)).toBe(true);
  await example.getByRole('button',{name:'Compare hulls in 3D'}).click();
  const canvas = example.locator('canvas');
  await expect(canvas).toBeFocused({timeout:45000});
  const estimate = await canvas.screenshot();
  await example.getByLabel('Hull',{exact:true}).selectOption('prepared');
  await expect.poll(async () => (await canvas.screenshot()).equals(estimate)).toBe(false);
  await example.getByLabel('Hull',{exact:true}).selectOption('estimate');
  await expect.poll(async () => (await canvas.screenshot()).equals(estimate)).toBe(true);
  await example.locator('summary').focus();
  await page.keyboard.press('Enter');
  await expect(canvas).toHaveCount(0);
});
