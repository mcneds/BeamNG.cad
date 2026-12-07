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
  const canvas = view.locator('canvas');
  async function supportSpan(checkReset = false) {
    const png = await canvas.screenshot({scale: 'css'});
    return page.evaluate(async ({encoded, checkReset}) => {
      const bytes = Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
      const image = await createImageBitmap(new Blob([bytes], {type:'image/png'}));
      const ctx = new OffscreenCanvas(image.width,image.height).getContext('2d')!;
      ctx.drawImage(image,0,0);
      const rgba = ctx.getImageData(0,0,image.width,image.height).data;
      let min = image.width, max = -1;
      for(let pixel=0;pixel<image.width*image.height;pixel++) {
        const [r,g,b] = rgba.subarray(4*pixel,4*pixel+3);
        if(b>205 && g>125 && g<205 && r<120) {
          const x=pixel%image.width;
          min=Math.min(min,x); max=Math.max(max,x);
        }
      }
      if (checkReset) {
        // Four positions measured in the 984 x 464 compiled editor after reset.
        for (const [nx,ny] of [[527.7514,151.1922],[606.7104,174.6884],[366.8819,263.7493],[448.5891,288.0634]]) {
          const scale = Math.min(image.width,image.height)/464;
          const cx = Math.round(image.width/2+(nx-492)*scale);
          const cy = Math.round(image.height/2+(ny-232)*scale);
          let found = false;
          for(let y=cy-3;y<=cy+3;y++) for(let x=cx-3;x<=cx+3;x++) {
            const i=4*(y*image.width+x);
            if(rgba[i]<120 && rgba[i+1]>125 && rgba[i+1]<205 && rgba[i+2]>205) found=true;
          }
          if(!found) throw Error('Missing support at native '+nx+', '+ny);
        }
      }
      image.close();
      return max-min;
    }, {encoded:png.toString('base64'),checkReset});
  }
  const initialSpan=await supportSpan(true);
  expect(initialSpan).toBeGreaterThan(10);
  await page.keyboard.press('=');
  expect(await supportSpan()).toBeGreaterThan(initialSpan*1.08);
  await page.keyboard.press('-');
  expect(Math.abs(await supportSpan()-initialSpan)).toBeLessThan(3);
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Home');
  expect(Math.abs(await supportSpan(true)-initialSpan)).toBeLessThan(3);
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
