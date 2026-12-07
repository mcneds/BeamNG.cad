import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import measurement from '../public/assets/coilover-measurement/manifest.json' with {type:'json'};

test('coilover guide shows the captured main spring and its measurement review with scripts disabled', async ({browser, baseURL}, testInfo) => {
  for (const [file,digest] of Object.entries(measurement.assets)) {
    const bytes=readFileSync(new URL('../public/assets/coilover-measurement/'+file,import.meta.url));
    expect(createHash('sha256').update(bytes).digest('hex')).toBe(digest);
  }
  const page=await browser.newPage({baseURL,javaScriptEnabled:false,viewport:testInfo.project.use.viewport});
  try {
    await page.goto('/guides/coilovers/#measure-the-main-spring');
    const example=page.locator('[data-doc-evidence="coilover-measurement"]').filter({has:page.locator('figure')}).last();
    for(const image of await example.locator('img').all()){
      await image.scrollIntoViewIfNeeded();
      await expect.poll(()=>image.evaluate(el=>(el as HTMLImageElement).naturalWidth)).toBeGreaterThan(300);
    }
    await expect(example.locator('figure')).toHaveCount(2);
    await expect(example).toContainText('Use measured values');
    const images=await example.locator('figure').evaluateAll(nodes=>nodes.map(el=>el.getBoundingClientRect().toJSON()));
    if ((page.viewportSize()?.width??0)<500) expect(images[1].top).toBeGreaterThanOrEqual(images[0].bottom);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  } finally {await page.close();}
});
