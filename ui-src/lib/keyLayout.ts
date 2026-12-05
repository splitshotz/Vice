/**
 * The keyboard overlay's layout, the same one vice/keys.py draws on screen.
 * Rows of [key id, label, width in key units]; a null id is a gap.
 */
export const KEY_LAYOUT: Array<Array<[string | null, string, number]>> = [
  [[null, '', 0.5], ['1', '1', 1], ['2', '2', 1], ['3', '3', 1], ['4', '4', 1], ['5', '5', 1]],
  [['TAB', 'Tab', 1.5], ['Q', 'Q', 1], ['W', 'W', 1], ['E', 'E', 1], ['R', 'R', 1]],
  [['SHIFT', 'Shift', 1.5], ['A', 'A', 1], ['S', 'S', 1], ['D', 'D', 1], ['F', 'F', 1]],
  [['CTRL', 'Ctrl', 1.5], ['SPACE', '', 4]],
];

/**
 * The full panel, the same as LAYOUT_FULL in vice/keys.py: 1 to 6, Q to B,
 * Caps and Alt (#258). Widths are in half units.
 */
export const KEY_LAYOUT_FULL: Array<Array<[string | null, string, number]>> = [
  [[null, '', 0.5], ['1', '1', 1], ['2', '2', 1], ['3', '3', 1], ['4', '4', 1], ['5', '5', 1], ['6', '6', 1]],
  [['TAB', 'Tab', 1.5], ['Q', 'Q', 1], ['W', 'W', 1], ['E', 'E', 1], ['R', 'R', 1], ['T', 'T', 1], ['Y', 'Y', 1]],
  [['CAPS', 'Caps', 1.5], ['A', 'A', 1], ['S', 'S', 1], ['D', 'D', 1], ['F', 'F', 1], ['G', 'G', 1], ['H', 'H', 1]],
  [['SHIFT', 'Shift', 2], ['Z', 'Z', 1], ['X', 'X', 1], ['C', 'C', 1], ['V', 'V', 1], ['B', 'B', 1]],
  [['CTRL', 'Ctrl', 1.5], ['ALT', 'Alt', 1.5], ['SPACE', '', 4.5]],
];

/** The mouse buttons, a row under either panel (MOUSE_ROW in vice/keys.py). */
export const MOUSE_ROW: Array<[string | null, string, number]> = [
  ['MOUSE_LEFT', 'LMB', 1.5],
  ['MOUSE_MIDDLE', 'MMB', 1],
  ['MOUSE_RIGHT', 'RMB', 1.5],
  [null, '', 0.5],
  ['MOUSE_BACK', 'M4', 1],
  ['MOUSE_FORWARD', 'M5', 1],
];

/** Panels the overlay can draw, the same as KEY_SETS in vice/keys.py. */
export const KEY_SETS = {compact: KEY_LAYOUT, full: KEY_LAYOUT_FULL} as const;
export type KeySetName = keyof typeof KEY_SETS;
export const DEFAULT_KEY_SET: KeySetName = 'compact';
const MOUSE_SUFFIX = '+mouse';

/** `name` when it is a known panel, the default otherwise. */
export function normalizeKeySet(name: unknown): KeySetName {
  const value = String(name ?? '').trim().toLowerCase().replace(MOUSE_SUFFIX, '');
  return value in KEY_SETS ? (value as KeySetName) : DEFAULT_KEY_SET;
}

/**
 * One panel name from the two settings, as vice/keys.py panel_name() makes it:
 * a set, ending in "+mouse" when the mouse row is on.
 */
export function keyPanelName(keySet: unknown, mouse: boolean): string {
  return normalizeKeySet(keySet) + (mouse ? MOUSE_SUFFIX : '');
}

/** Grid columns a panel needs: its widest row, in half units. */
export function keyLayoutColumns(rows: Array<Array<[string | null, string, number]>>): number {
  return Math.max(...rows.map(row => row.reduce((sum, [, , span]) => sum + span * 2, 0)));
}

/** Keyboards the panel can be labelled for, the same as vice/keys.py. */
export const KEY_LAYOUTS = ['qwerty', 'azerty'] as const;
export type KeyLayoutName = (typeof KEY_LAYOUTS)[number];
export const DEFAULT_KEY_LAYOUT: KeyLayoutName = 'qwerty';

/**
 * Labels that differ from KEY_LAYOUT's, by key id. Ids name the physical key,
 * so the same key lights up on either layout; only what is printed on it
 * changes. On AZERTY the Q, W and A keys print A, Z and Q. The number row
 * keeps 1 to 5, the names games and players use for those keys.
 */
const LAYOUT_LABELS: Record<KeyLayoutName, Record<string, string>> = {
  qwerty: {},
  azerty: {Q: 'A', W: 'Z', A: 'Q', Z: 'W'},
};

/** `name` when it is a known layout, the default otherwise. */
export function normalizeKeyLayout(name: unknown): KeyLayoutName {
  const value = String(name ?? '').trim().toLowerCase();
  return (KEY_LAYOUTS as readonly string[]).includes(value) ? (value as KeyLayoutName) : DEFAULT_KEY_LAYOUT;
}

/** Panel `keySet` with the labels of layout `name`. Same keys, same widths. */
export function keyLayoutRows(name: unknown, keySet?: unknown): typeof KEY_LAYOUT {
  const labels = LAYOUT_LABELS[normalizeKeyLayout(name)];
  const base = KEY_SETS[normalizeKeySet(keySet)];
  const rows = String(keySet ?? '').endsWith(MOUSE_SUFFIX) ? [...base, MOUSE_ROW] : base;
  return rows.map(row =>
    row.map(([id, label, span]): [string | null, string, number] => [
      id,
      id !== null && labels[id] !== undefined ? labels[id] : label,
      span,
    ]),
  );
}

export type KeyInterval = [number, number, string];

/** Keys held at `time`, from intervals sorted by start. */
export function keysAt(intervals: KeyInterval[], time: number): Set<string> {
  const held = new Set<string>();
  for (const [from, to, key] of intervals) {
    if (from > time) break;
    if (time < to) held.add(key);
  }
  return held;
}
