import {test, expect} from '@playwright/test';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import manifest from '../public/assets/expo/manifest.json' with {type:'json'};

test('published expo assets match the reviewed shots', () => {
  for (const [name, shot] of Object.entries(manifest)) {
    const ext = 'duration' in shot ? 'mp4' : 'webp';
    const bytes = readFileSync(new URL('../public/assets/expo/'+name+'.'+ext, import.meta.url));
    expect(createHash('sha256').update(bytes).digest('hex')).toBe(shot.sha256);
    expect(shot.sourceSha256).toMatch(/^[a-f0-9]{64}$/);
  }
});

test('each concept opens with a visual on desktop and phone', async ({page}) => {
  for (const slug of ['pipeline','geometry','wrapping','calibration','components','joints','mechanisms','wheels-drivetrain','verification']) {
    await page.goto('/concepts/'+slug+'/');
    const article = page.locator('.sl-markdown-content');
    const first = article.locator('figure, .expo-figures').first();
    await expect(first).toBeVisible();
    await expect(first.locator('img,svg,video').first()).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBe(true);
  }
});

test('silent motion examples play on demand and expose a caption without JavaScript', async ({browser,baseURL}) => {
  const page = await browser.newPage({javaScriptEnabled:false,baseURL,viewport:{width:390,height:844}});
  try {
    for (const slug of ['mechanisms','verification']) {
      await page.goto('/concepts/'+slug+'/');
      const clip = page.locator('.expo-figures video');
      await expect(clip).toHaveAttribute('controls','');
      await expect(clip).toHaveAttribute('preload','none');
      await expect(clip.locator('..').locator('figcaption')).toBeVisible();
      await clip.evaluate(async el => { const video=el as HTMLVideoElement; await video.play(); });
      await expect.poll(()=>clip.evaluate(el=>(el as HTMLVideoElement).currentTime)).toBeGreaterThan(0);
    }
  } finally { await page.close(); }
});
