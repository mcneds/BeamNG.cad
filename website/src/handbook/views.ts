type Measurement = { left: number; top: number; width: number; height: number; margin: number[]; font: string; points: number };
export type ViewNode = { measure?: Measurement } & (
  | { kind: 'field' | 'choice'; text: string; multiline?: boolean }
  | { kind: 'check'; text: string; checked: boolean; enabled?: boolean }
  | { kind: 'label'; text: string; bold: boolean }
  | { kind: 'button'; text: string; id: string; enabled: boolean; padding: number[]; style: string }
  | { kind: 'group'; layout: 'column' | 'row'; title?: string; children: ViewNode[] });
