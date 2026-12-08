import rehypeKatex from 'rehype-katex';

/** Shared by Markdown, MDX and explicitly labelled equations. */
export const mathOptions = Object.freeze({
  output: 'htmlAndMathml',
  strict: 'error',
  trust: false,
  macros: Object.freeze({
    '\\vect': '\\boldsymbol{#1}',
    '\\mat': '\\mathbf{#1}',
    '\\unit': '\\,\\mathrm{#1}',
  }),
});

/** rehype-katex reports malformed TeX as a warning; handbook builds must fail. */
export function renderMath() {
  const render = rehypeKatex({ ...mathOptions, macros: { ...mathOptions.macros } });
  return (tree, file) => {
    const first = file.messages.length;
    render(tree, file);
    const error = file.messages.slice(first).find(message => message.source === 'rehype-katex');
    if (error) file.fail(error);
  };
}
