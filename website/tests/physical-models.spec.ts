import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { changes, groupFor, registry, sourceHashes } from '../scripts/doc-evidence.mjs';
import { modelMethods } from '../src/lib/physical-model-catalog';

const pages = {
  'physical-models': 'model-reference',
  wrapping: 'model-reference',
  calibration: 'model-reference',
  components: 'model-reference',
  joints: 'model-reference',
  mechanisms: 'vehicle-reference',
  'wheels-drivetrain': 'vehicle-reference',
};

test('model explanations fingerprint the implementation and tests they cite', () => {
  for (const [slug, group] of Object.entries(pages)) {
    expect(groupFor(`concepts/${slug}`)).toBe(group);
    expect(groupFor(`concepts/${slug}.mdx`)).toBe(group);
    const hashes = sourceHashes(group);
    const source = readFileSync(new URL(`../src/content/docs/concepts/${slug}.mdx`, import.meta.url), 'utf8');
    for (const match of source.matchAll(/https:\/\/github\.com\/mcneds\/BeamNG\.cad\/blob\/main\/([^\s)#]+)(?:#[^\s)]+)?/g)) {
      const path = decodeURIComponent(match[1]);
      if (/\.(py|cs|json|lua|ts|mjs)$/.test(path)) {
        expect(Object.hasOwn(hashes, path), `${slug}: untracked implementation link ${path}`).toBe(true);
      }
    }
  }
});

test('structural and dynamics source drift requires its own model review', () => {
  const saved = registry();
  for (const [group, path] of [
    ['model-reference', 'dependencies/cad-calibration/Test Harness/frame_harness/shell.py'],
    ['vehicle-reference', 'tools/mochi_campaign/dynamics.py'],
  ]) {
    const record = structuredClone(saved);
    expect(record.groups[group].hashes[path]).toMatch(/^[a-f0-9]{64}$/);
    record.groups[group].hashes[path] = '0'.repeat(64);
    expect(changes(group, record)).toContain(path);
    expect(record.groups['frame-calibration']).toEqual(saved.groups['frame-calibration']);
    expect(record.groups.verification).toEqual(saved.groups.verification);
  }
});

test('the model catalog covers every contributor method and fingerprints its implementation owners', () => {
  const contributor = readFileSync(new URL('../../CONTRIBUTING.md', import.meta.url), 'utf8')
    .split('### Mathematical and numerical methods')[1].split('### Reference vehicle')[0];
  const names = [...contributor.matchAll(/^\| ([^|]+) \|/gm)]
    .map(match => match[1].trim()).filter(name => name !== 'Method' && name !== '---');
  expect(modelMethods.map(method => method.name)).toEqual(names);
  expect(new Set(modelMethods.map(method => method.id)).size).toBe(names.length);
  const hashes = sourceHashes('model-reference');
  for (const method of modelMethods) {
    expect(method.implementation.length, method.id).toBeGreaterThan(0);
    for (const owner of method.implementation) {
      expect(Object.hasOwn(hashes, owner.path), `${method.id}: untracked owner ${owner.path}`).toBe(true);
      const source = readFileSync(new URL('../../' + owner.path, import.meta.url), 'utf8');
      expect(source.split(/\r?\n/)[owner.line - 1], `${method.id}: stale code link to ${owner.symbol}`)
        .toMatch(new RegExp(`^def ${owner.symbol}\\(`));
    }
  }
});

test('model pages and interactive diagrams fit both themes and viewport sizes', async ({ page }, testInfo) => {
  test.setTimeout(60_000); // Includes all twelve catalog entries in both themes.
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const theme of ['light', 'dark']) {
    for (const [slug, group] of Object.entries(pages)) {
      await page.goto(`/concepts/${slug}/`);
      await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
      await expect(page.locator('.review-stamp').getByRole('link', {
        name: group === 'model-reference' ? 'Physical models and structural references' : 'Vehicle dynamics and tire references',
      })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${slug} in ${theme}`).toBe(true);
      const figure = page.locator('[data-model-figure]');
      if (await figure.count()) {
        await expect(figure.locator('summary')).toHaveText('Example assumptions and calculation');
        await expect(figure.getByRole('img')).toHaveCount(slug === 'mechanisms' ? 1 : 2);
        await figure.screenshot({ path: testInfo.outputPath(`${slug}-${theme}.png`) });
      }
      if (slug === 'physical-models') {
        const methods = page.locator('[data-model-method]');
        await expect(methods).toHaveCount(modelMethods.length);
        for (const method of modelMethods) {
          const entry = methods.filter({ has: page.locator(`#method-${method.id}`) });
          await expect(entry.getByRole('img')).toHaveCount(1);
          await expect(entry.getByRole('heading', { name: 'Implementation in this project' })).toBeVisible();
          await entry.screenshot({ path: testInfo.outputPath(`method-${method.id}-${theme}.png`) });
        }
      }
    }
  }
  expect(errors).toEqual([]);
});

test('the model index and explanatory diagrams work without JavaScript', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL, viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  try {
    await page.goto('/concepts/physical-models/');
    await expect(page.getByRole('heading', { name: 'Choose the model by the question' })).toBeVisible();
    await expect(page.getByRole('link', { name: '3D Timoshenko tube reference', exact: true })).toHaveAttribute('href', '#timoshenko-tube-reference');
    await expect(page.locator('[data-model-method]')).toHaveCount(12);
    for (const method of modelMethods) {
      const entry = page.locator(`[data-model-method="${method.id}"]`);
      await expect(entry.getByRole('img')).toBeVisible();
      await expect(entry.getByText('Why this method', { exact: true })).toBeVisible();
      await expect(entry.getByText('Alternative and tradeoff', { exact: true })).toBeVisible();
    }
    for (const slug of ['physical-models', 'calibration', 'components', 'mechanisms']) {
      await page.goto(`/concepts/${slug}/`);
      const figure = page.locator('[data-model-figure]');
      await expect(figure).toBeVisible();
      await expect(figure.getByRole('img')).toHaveCount(slug === 'mechanisms' ? 1 : 2);
      await expect(figure.locator('summary')).toHaveText('Example assumptions and calculation');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    }
  } finally { await context.close(); }
});

test('the tube lesson separates geometry, element degrees of freedom and elastic response from calibration', async ({ page }, testInfo) => {
  await page.goto('/concepts/physical-models/');
  const explorer = page.locator('cad-physical-model[data-kind="beam-model"]');
  await expect(explorer).toHaveAttribute('data-ready', 'true');
  await expect(explorer.locator('[data-topology], [data-stiffness]')).toHaveCount(0);
  await expect(explorer.getByRole('button', { name: /fit|stiffness/i })).toHaveCount(0);
  const load = explorer.getByRole('slider', { name: 'End load' });
  const values = () => explorer.locator('[data-tube-stage]').evaluate(element => ({
    stage: (element as HTMLElement).dataset.tubeStage,
    tip: Number((element as HTMLElement).dataset.tipMm),
    load: Number((element as HTMLElement).dataset.referenceLoadN),
  }));
  const initial = await values();
  expect(initial.stage).toBe('loaded');
  expect(initial.tip).toBeCloseTo(3.234814183, 8);
  const fixed = () => explorer.locator('[data-fixed=true]').evaluate(node =>
    [node.getAttribute('cx'), node.getAttribute('cy')]);
  const initialFixed = await fixed();
  await explorer.getByRole('button', { name: '1. Tube geometry' }).click();
  expect(await values()).toEqual({ stage: 'geometry', tip: 0, load: 0 });
  await expect(load).toBeHidden();
  await expect(explorer.getByRole('heading', { name: 'Physical tube' })).toBeVisible();
  await explorer.screenshot({ path: testInfo.outputPath('tube-geometry.png') });
  await explorer.getByRole('button', { name: '2. Beam element' }).click();
  expect((await values()).stage).toBe('element');
  await expect(explorer.getByText('6 per end', { exact: true })).toBeVisible();
  await expect(load).toBeHidden();
  await explorer.screenshot({ path: testInfo.outputPath('tube-element.png') });
  await explorer.getByRole('button', { name: '3. Apply a load' }).click();
  expect(await values()).toEqual(initial);
  await load.focus();
  await load.press('Home');
  expect(await values()).toEqual({ stage: 'loaded', tip: 0, load: 0 });
  expect(await explorer.locator('[data-section-rotation-rad]').evaluateAll(markers =>
    markers.every(marker => Number((marker as HTMLElement).dataset.sectionRotationRad) === 0))).toBe(true);
  await load.press('End');
  expect((await values()).tip).toBeCloseTo(initial.tip * 1.5, 9);
  expect(await fixed()).toEqual(initialFixed);
  await expect(explorer.locator('[data-section-index="0"]')).toHaveAttribute('data-section-rotation-rad', '0');
  expect(Number(await explorer.locator('[data-section-index="24"]').getAttribute('data-section-rotation-rad'))).toBeLessThan(0);
  await expect(load).toBeFocused();
  await expect(load).toHaveAttribute('aria-valuetext', '150 newtons');
  await explorer.screenshot({ path: testInfo.outputPath('tube-loaded-maximum.png') });
  await expect(page.getByRole('link', { name: 'worked calibration example', exact: true })).toHaveAttribute('href', '/concepts/calibration/#worked-calibration-example');
});

test('the separate calibration example changes response while preserving its supports and topology', async ({ page }, testInfo) => {
  await page.goto('/concepts/calibration/');
  const explorer = page.locator('cad-physical-model[data-kind="beam-calibration"]');
  await expect(explorer).toHaveAttribute('data-ready', 'true');
  const graph = explorer.locator('svg[data-topology]');
  const topology = await graph.getAttribute('data-topology');
  const fixed = () => graph.locator('[data-fixed=true]').evaluateAll(nodes =>
    nodes.map(node => [node.getAttribute('cx'), node.getAttribute('cy')]));
  const initialFixed = await fixed();
  await expect(graph.locator('[data-node]')).toHaveCount(8);
  const values = () => explorer.locator('[data-reference-tip-mm]').evaluate(element => ({
    reference: Number((element as HTMLElement).dataset.referenceTipMm),
    graph: Number((element as HTMLElement).dataset.graphTipMm),
  }));
  const initial = await values();
  expect(initial.graph / initial.reference).toBeGreaterThan(2);

  await explorer.getByRole('button', { name: '3. Fit mean tip response' }).click();
  const fitted = await values();
  expect(fitted.graph).toBeCloseTo(fitted.reference, 9);
  expect(await fixed()).toEqual(initialFixed);
  await expect(graph).toHaveAttribute('data-topology', topology!);
  await expect(explorer.locator('[data-model-observation]')).toContainText('nodes, connections and load are unchanged');
  await explorer.screenshot({ path: testInfo.outputPath('beam-fitted.png') });
  const fittedScale = await graph.getAttribute('data-stiffness');
  await explorer.getByRole('button', { name: '1. Remove load' }).click();
  await expect(graph).toHaveAttribute('data-stiffness', fittedScale!);
  expect(await values()).toEqual({ reference: 0, graph: 0 });

  const load = explorer.getByRole('slider', { name: 'End load' });
  await load.focus();
  await load.press('Home');
  expect(await values()).toEqual({ reference: 0, graph: 0 });
  await expect(explorer.locator('[data-model-observation]')).toContainText('no load');
  expect(await fixed()).toEqual(initialFixed);
  await load.press('End');
  const maximum = await values();
  expect(maximum.reference).toBeCloseTo(initial.reference * 1.5, 9);
  expect(maximum.graph).toBeCloseTo(maximum.reference, 9);
  await expect(load).toBeFocused();
  await expect(load).toHaveAttribute('aria-valuetext', '150 newtons');
  await explorer.screenshot({ path: testInfo.outputPath('beam-maximum.png') });
});

test('changing sheet load direction distinguishes a missing response from stiffness', async ({ page }, testInfo) => {
  await page.goto('/concepts/components/');
  const explorer = page.locator('cad-physical-model');
  await expect(explorer).toHaveAttribute('data-ready', 'true');
  await expect(explorer.locator('[data-sheet-response=absent]')).toContainText('No transverse solution');
  await expect(explorer.locator('[data-sheet-response=absent] .model-surface')).toHaveCount(0);
  await expect(explorer.locator('[data-sheet-response=push]')).toContainText('Bending + transverse shear');
  await explorer.getByRole('button', { name: '2. Pull in plane' }).click();
  await expect(explorer.locator('[data-sheet-response=pull]')).toHaveCount(2);
  await expect(explorer.locator('[data-sheet-response=absent]')).toHaveCount(0);
  await explorer.screenshot({ path: testInfo.outputPath('sheet-pull.png') });
  await explorer.getByRole('button', { name: '1. See the plane' }).click();
  await expect(explorer.getByText('Out of plane', { exact: true })).toHaveCount(2);
  await explorer.getByRole('button', { name: '3. Push across plane' }).click();
  await expect(explorer.locator('[data-model-observation]')).toContainText('starting geometry');
  await explorer.screenshot({ path: testInfo.outputPath('sheet-push.png') });
});

test('moving the spring inward changes travel and force but the mass view uses its reference pose', async ({ page }, testInfo) => {
  await page.goto('/concepts/mechanisms/');
  const explorer = page.locator('cad-physical-model');
  await expect(explorer).toHaveAttribute('data-ready', 'true');
  const values = () => explorer.locator('[data-compression-mm]').evaluate(element => ({
    compression: Number((element as HTMLElement).dataset.compressionMm),
    force: Number((element as HTMLElement).dataset.springForceN),
  }));
  const travel = explorer.getByRole('slider', { name: 'Wheel lift' });
  await travel.evaluate(input => {
    (input as HTMLInputElement).value = '20';
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  const outer = await values();
  await explorer.getByRole('button', { name: '2. Move spring inward' }).click();
  const inner = await values();
  expect(inner.compression / outer.compression).toBeCloseTo(.5, 3);
  expect(inner.force / outer.force).toBeCloseTo(2, 2);
  await expect(explorer.getByRole('slider', { name: 'Wheel lift' })).toHaveValue('20');
  await explorer.screenshot({ path: testInfo.outputPath('spring-inward.png') });
  await explorer.getByRole('slider', { name: 'Wheel lift' }).press('Home');
  expect((await values()).compression).toBe(0);
  await travel.press('End');
  await explorer.getByRole('slider', { name: 'Spring position along arm' }).press('End');
  const measurementClearsWheel = await explorer.locator('svg').evaluate(svg => {
    const measurement = svg.querySelector<SVGGElement>('[data-spring-measurement]')!.getBBox();
    const wheel = svg.querySelector<SVGCircleElement>('.model-wheel')!;
    const tireLeft = wheel.cx.baseVal.value - wheel.r.baseVal.value - 5;
    return measurement.x + measurement.width < tireLeft;
  });
  expect(measurementClearsWheel).toBe(true);
  await explorer.screenshot({ path: testInfo.outputPath('spring-maximum.png') });
  await explorer.getByRole('button', { name: '3. Compare moving mass' }).click();
  await expect(explorer.locator('[data-suspension-mode=mass]')).toBeVisible();
  await expect(explorer.locator('svg[data-wheel-lift-mm]')).toHaveAttribute('data-wheel-lift-mm', '0');
  await expect(explorer.locator('[data-model-observation]')).toContainText('3 kg');
  await expect(explorer.locator('[data-model-observation]')).toContainText('2 kg');
  await expect(explorer.locator('[data-suspension-inputs]')).toBeHidden();
  await expect(explorer.locator('[data-energy-split]')).toHaveText('1.5 kg from centre-of-mass motion + 0.5 kg from rotation = 2 kg.');
  await explorer.screenshot({ path: testInfo.outputPath('suspension-mass.png') });
});
