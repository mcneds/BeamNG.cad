import test from 'node:test';
import assert from 'node:assert/strict';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import remarkMath from 'remark-math';
import { load } from 'cheerio';
import { renderMath } from './math-rendering.mjs';
import evidenceTags from './remark-doc-evidence.mjs';

const processor = await createMarkdownProcessor({
  remarkPlugins: [remarkMath, evidenceTags], rehypePlugins: [renderMath],
});
const source = String.raw`The stiffness relation is $\mat K\vect u=\vect f$.

$$
\begin{bmatrix} K_{bb}&K_{bi}\\K_{ib}&K_{ii}\end{bmatrix}
\begin{bmatrix}u_b\\u_i\end{bmatrix}
=\begin{bmatrix}f_b\\0\end{bmatrix},\qquad
K_c=K_{bb}-K_{bi}K_{ii}^{-1}K_{ib}.
$$

The wheel force is $F_w=100\unit{N}$.
`;

test('real handbook equations render as visual math and accessible MathML', async () => {
  const { code } = await processor.render(source, {
    fileURL: new URL('../src/content/docs/math/solvers/static-condensation.mdx', import.meta.url),
  });
  const $ = load(code);
  assert.equal($('.katex').length, 3);
  assert.equal($('math').length, 3);
  assert.equal($('.katex-display').length, 1);
  assert.equal($('annotation[encoding="application/x-tex"]').length, 3);
  assert.equal($('.katex-error').length, 0);
  assert.ok($('p[data-doc-evidence]').length >= 1);
  assert.equal($('script, link[href^="https:"]').length, 0);
});

test('malformed and unsupported equations fail authoring rather than shipping red error text', async () => {
  for (const latex of [String.raw`$\frac{1}{$`, String.raw`$\unknownhandbookcommand{x}$`]) {
    await assert.rejects(processor.render(latex), /Could not render math/);
  }
});

test('code samples keep literal dollars and command names', async () => {
  const { code } = await processor.render('`$env:SITE_URL` and `$x$` are code.');
  const $ = load(code);
  assert.equal($('.katex').length, 0);
  assert.equal($('code').first().text(), '$env:SITE_URL');
  assert.equal($('code').last().text(), '$x$');
});

test('TeX cannot introduce trusted HTML or executable links', async () => {
  await assert.rejects(processor.render(String.raw`$\htmlClass{bad}{x}$`), /Could not render math/);
});
