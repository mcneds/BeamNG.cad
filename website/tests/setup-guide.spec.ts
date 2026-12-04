import {test, expect} from '@playwright/test';
import {controls, lookup, sections} from '../src/handbook/panels';

test('first vehicle shows the captured menus and links to the same controls', async ({page}) => {
  await page.goto('/start/first-vehicle/');
  const article = page.locator('.sl-markdown-content');
  for (const id of ['new-from-cad','set-to-selected','scan-native-mates','prepare-actual-hull','regenerate-physics-package','check-archive-spawn']) {
    const active = article.locator('[data-wf-id="'+id+'"].highlighted');
    await expect(active).toHaveText(lookup(id).button.text);
    await expect(active.locator('xpath=ancestor::figure/figcaption')).toHaveText(lookup(id).menu.stage);
  }
  await article.locator('a[data-wf-id="new-from-cad"]').click();
  await expect(page).toHaveURL(/workspace-panels\/#new-from-cad$/);
  await expect(page.locator('#new-from-cad .highlighted')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBe(true);
});

test('control groups start closed and every captured button has a reference', async ({page}) => {
  await page.goto('/reference/workspace-panels/');
  await expect(page.locator('details.stage[open]')).toHaveCount(0);
  for (const stage of sections.keys()) {
    expect(await page.locator('a[href="#section-'+stage.toLowerCase()+'"]').count()).toBeGreaterThan(0);
  }
  await expect(page.locator('details.menu-context')).toHaveCount(controls.size);
  const ids = await page.locator('details.stage section[id]').evaluateAll(nodes=>nodes.map(el=>el.id).sort());
  expect(ids).toEqual([...controls.keys()].sort());
  await page.locator('details.stage > summary').first().focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('details.stage[open]')).toHaveCount(1);
});

test('first vehicle menus show without JavaScript', async ({browser,baseURL}) => {
  const page=await browser.newPage({baseURL,javaScriptEnabled:false,viewport:{width:390,height:844}});
  try {
    await page.goto('/start/first-vehicle/');
    await expect(page.locator('figure .wf-button.highlighted')).toHaveCount(6);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBe(true);
  } finally {await page.close();}
});
