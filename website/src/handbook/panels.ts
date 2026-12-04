import snapshot from './workspace-menus.json' with { type: 'json' };
import type { ViewNode } from './views';

type Button = Extract<ViewNode, { kind: 'button' }>;
type Menu = { stage: string; panel: ViewNode };
type Entry = { button: Button; menu: Menu };
export const controls = new Map<string, Entry>();
function index(node: ViewNode, menu: Menu, anchor: string) {
  if (node.kind === 'group') {
    for (const child of node.children) index(child, menu, anchor);
  } else if (node.kind === 'button' && (node.id === anchor || !controls.has(node.id))) {
    controls.set(node.id, { button: node, menu });
  }
}
for (const [anchor, menu] of Object.entries(snapshot) as [string, Menu][]) {
  index(menu.panel, menu, anchor);
  if (controls.get(anchor)?.menu !== menu) throw new Error('Missing captured control ' + anchor);
}
export function lookup(id: string) {
  const entry = controls.get(id);
  if (!entry) throw new Error('Missing WinForms control ' + id);
  return entry;
}
export const sections = new Map<string, Entry[]>();
for (const entry of controls.values()) {
  const stage = entry.menu.stage.split(' · ')[0];
  if (!sections.has(stage)) sections.set(stage, []);
  sections.get(stage)!.push(entry);
}
