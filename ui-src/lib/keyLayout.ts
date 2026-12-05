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

type Row = Array<[string | null, string, number]>;

/**
 * The extended panel, the same as LAYOUT_FULL in vice/keys.py: 1 to 6, Q to
 * B, Caps and Alt (#258). Widths are in half units.
 */
export const KEY_LAYOUT_FULL: Row[] = [
  [[null, '', 0.5], ['1', '1', 1], ['2', '2', 1], ['3', '3', 1], ['4', '4', 1], ['5', '5', 1], ['6', '6', 1]],
  [['TAB', 'Tab', 1.5], ['Q', 'Q', 1], ['W', 'W', 1], ['E', 'E', 1], ['R', 'R', 1], ['T', 'T', 1], ['Y', 'Y', 1]],
  [['CAPS', 'Caps', 1.5], ['A', 'A', 1], ['S', 'S', 1], ['D', 'D', 1], ['F', 'F', 1], ['G', 'G', 1], ['H', 'H', 1]],
  [['SHIFT', 'Shift', 2], ['Z', 'Z', 1], ['X', 'X', 1], ['C', 'C', 1], ['V', 'V', 1], ['B', 'B', 1]],
  [['CTRL', 'Ctrl', 1.5], ['ALT', 'Alt', 1.5], ['SPACE', '', 4.5]],
];

const keys = (ids: string): Row => ids.split(' ').map(k => [k, k, 1]);

/** The whole main block of a keyboard, LAYOUT_KEYBOARD in vice/keys.py. */
export const KEY_LAYOUT_KEYBOARD: Row[] = [
  [['ESC', 'Esc', 1], [null, '', 0.5], ...keys('F1 F2 F3 F4'), [null, '', 0.5], ...keys('F5 F6 F7 F8'), [null, '', 0.5], ...keys('F9 F10 F11 F12')],
  [['GRAVE', '`', 1], ...keys('1 2 3 4 5 6 7 8 9 0'), ['MINUS', '-', 1], ['EQUAL', '=', 1], ['BACKSPACE', 'Bksp', 2]],
  [['TAB', 'Tab', 1.5], ...keys('Q W E R T Y U I O P'), ['LEFTBRACE', '[', 1], ['RIGHTBRACE', ']', 1], ['BACKSLASH', '\\', 1.5]],
  [['CAPS', 'Caps', 2], ...keys('A S D F G H J K L'), ['SEMICOLON', ';', 1], ['APOSTROPHE', "'", 1], ['ENTER', 'Enter', 2]],
  [['SHIFT', 'Shift', 2.5], ...keys('Z X C V B N M'), ['COMMA', ',', 1], ['DOT', '.', 1], ['SLASH', '/', 1]],
  [['CTRL', 'Ctrl', 1.5], ['LEFTMETA', 'Win', 1.5], ['ALT', 'Alt', 1.5], ['SPACE', '', 6]],
];

/** The mouse buttons, a row under any panel (MOUSE_ROW in vice/keys.py). */
export const MOUSE_ROW: Row = [
  ['MOUSE_LEFT', 'LMB', 1.5],
  ['MOUSE_MIDDLE', 'MMB', 1],
  ['MOUSE_RIGHT', 'RMB', 1.5],
  [null, '', 0.5],
  ['MOUSE_BACK', 'M4', 1],
  ['MOUSE_FORWARD', 'M5', 1],
];

/** Layouts a panel is drawn from, the same as KEY_SETS in vice/keys.py. */
export const KEY_SETS: Record<string, Row[]> = {
  compact: KEY_LAYOUT,
  full: KEY_LAYOUT_FULL,
  keyboard: KEY_LAYOUT_KEYBOARD,
  none: [],
};
export const DEFAULT_KEY_SET = 'compact';

/** Built-in presets onto the layout each draws whole (BUILTIN_PRESETS). */
export const BUILTIN_PRESETS: Record<string, string> = {
  standard: 'compact',
  extended: 'full',
  keyboard: 'keyboard',
};
export const DEFAULT_KEY_PRESET = 'standard';

export type KeyLook = {
  panel_opacity: number;
  key_opacity: number;
  radius: number;
  gap: number;
  label_size: number;
  panel_color: string;
  key_color: string;
  held_color: string;
  text_color: string;
  pressed_only: boolean;
  fade_ms: number;
};

export type KeyPreset = {name: string; base: string; keys: string[]; look?: Partial<KeyLook>};

/** The overlay's own look, LOOK_DEFAULTS in vice/keys.py. */
export const LOOK_DEFAULTS: KeyLook = {
  panel_opacity: 0.88,
  key_opacity: 1.0,
  radius: 1.0,
  gap: 1.0,
  label_size: 1.0,
  panel_color: '',
  key_color: '',
  held_color: '',
  text_color: '',
  pressed_only: false,
  fade_ms: 160,
};

/** Only the settings of `look` that differ from the defaults. */
export function lookOverrides(look: Partial<KeyLook>): Partial<KeyLook> {
  const out: Record<string, unknown> = {};
  for (const [name, value] of Object.entries(look)) {
    if (name in LOOK_DEFAULTS && value !== (LOOK_DEFAULTS as Record<string, unknown>)[name]) out[name] = value;
  }
  return out as Partial<KeyLook>;
}

/**
 * The look in force: the overlay's over the defaults, or the chosen preset's
 * own instead when it has one (effective_look in vice/keys.py).
 */
export function effectiveLook(look: unknown, presets: KeyPreset[], preset: string): KeyLook {
  const own = presets.find(p => p.name === preset)?.look;
  return {...LOOK_DEFAULTS, ...((own ?? (look as Partial<KeyLook>)) ?? {})};
}

const MOUSE_SUFFIX = '+mouse';
const KEY_ID = /^[A-Z0-9_]{1,20}$/;

/** evdev names the panels call something else (EVDEV_TO_KEY in vice/keys.py). */
const EVDEV_TO_KEY: Record<string, string> = {
  KEY_TAB: 'TAB',
  KEY_CAPSLOCK: 'CAPS',
  KEY_LEFTSHIFT: 'SHIFT',
  KEY_RIGHTSHIFT: 'SHIFT',
  KEY_LEFTCTRL: 'CTRL',
  KEY_RIGHTCTRL: 'CTRL',
  KEY_LEFTALT: 'ALT',
  KEY_RIGHTALT: 'ALT',
  KEY_SPACE: 'SPACE',
};

/** The panel id of a key: evdev name, captured combo, or an id already. */
export function keyId(name: unknown): string | null {
  let value = String(name ?? '').trim().toUpperCase().split('+').pop() ?? '';
  if (EVDEV_TO_KEY[value]) return EVDEV_TO_KEY[value];
  value = value.replace(/^KEY_/, '');
  if (EVDEV_TO_KEY[`KEY_${value}`]) return EVDEV_TO_KEY[`KEY_${value}`];
  if (!KEY_ID.test(value) || value === 'RESERVED' || value === 'UNKNOWN' || value.startsWith('BTN_')) return null;
  return value;
}

function layoutIds(base: string): string[] {
  return (KEY_SETS[base] ?? []).flat().flatMap(([id]) => (id ? [id] : []));
}

/** A preset's keys as panel ids, deduplicated, in order. */
export function normalizePresetKeys(raw: unknown): string[] {
  const out: string[] = [];
  for (const item of Array.isArray(raw) ? raw : []) {
    const id = keyId(item);
    if (id && !id.startsWith('MOUSE_') && !out.includes(id)) out.push(id);
  }
  return out;
}

/** One panel string, as panel_name() in vice/keys.py makes it. */
export function panelName(base: string, ids: string[] | null, mouse: boolean): string {
  const layout = base in KEY_SETS ? base : DEFAULT_KEY_SET;
  let keysPart = '';
  if (ids !== null) {
    const norm = normalizePresetKeys(ids);
    const whole = layout !== 'none' && norm.join(',') === layoutIds(layout).join(',');
    if (!whole) keysPart = '|' + norm.join(',');
  } else if (layout === 'none') {
    keysPart = '|';
  }
  return layout + keysPart + (mouse ? MOUSE_SUFFIX : '');
}

/** The panel string for a preset id or user preset name. */
export function presetPanel(preset: string, presets: KeyPreset[], mouse: boolean): string {
  const builtin = BUILTIN_PRESETS[preset.toLowerCase()];
  if (builtin) return panelName(builtin, null, mouse);
  const own = presets.find(p => p.name === preset);
  if (own) return panelName(own.base, own.keys, mouse);
  return panelName(BUILTIN_PRESETS[DEFAULT_KEY_PRESET], null, mouse);
}

function parsePanel(name: unknown): {base: string; ids: string[] | null; mouse: boolean} {
  let value = String(name ?? '').trim();
  const mouse = value.toLowerCase().endsWith(MOUSE_SUFFIX);
  if (mouse) value = value.slice(0, -MOUSE_SUFFIX.length);
  const bar = value.indexOf('|');
  const base = (bar >= 0 ? value.slice(0, bar) : value).trim().toLowerCase();
  if (!(base in KEY_SETS)) return {base: DEFAULT_KEY_SET, ids: null, mouse};
  const ids = bar >= 0 ? normalizePresetKeys(value.slice(bar + 1).split(',')) : base === 'none' ? [] : null;
  return {base, ids, mouse};
}

const extraLabel = (k: string) => (k.length <= 3 ? k : k[0] + k.slice(1, 5).toLowerCase());

const KNOWN_LABELS: Record<string, string> = Object.fromEntries(
  [...KEY_LAYOUT_KEYBOARD, ...KEY_LAYOUT_FULL, ...KEY_LAYOUT, MOUSE_ROW]
    .flat()
    .flatMap(([id, label]) => (id && label ? [[id, label]] : [])),
);

function panelRows(name: unknown): Row[] {
  const {base, ids, mouse} = parsePanel(name);
  let rows: Row[];
  if (ids === null) {
    rows = KEY_SETS[base].map(row => [...row]);
  } else {
    const chosen = new Set(ids);
    rows = KEY_SETS[base]
      .map(row => row.map(([id, label, span]): [string | null, string, number] =>
        id === null || chosen.has(id) ? [id, label, span] : [null, '', span],
      ))
      .filter(row => row.some(([id]) => id !== null));
    const onLayout = new Set(layoutIds(base));
    const added = ids.filter(id => !onLayout.has(id));
    for (let at = 0; at < added.length; at += 7) {
      rows.push(added.slice(at, at + 7).map((id): [string, string, number] => [id, KNOWN_LABELS[id] ?? extraLabel(id), 1]));
    }
  }
  if (mouse) rows.push([...MOUSE_ROW]);
  return rows;
}

/** Every key id on panel `name`. */
export function panelKeys(name: unknown): string[] {
  return panelRows(name).flat().flatMap(([id]) => (id ? [id] : []));
}

/** Whether a panel reads letters beyond the standard ones (privacy note). */
export function panelReadsText(name: unknown): boolean {
  const standard = new Set(layoutIds('compact'));
  return panelKeys(name).some(id => /^[A-Z]$/.test(id) && !standard.has(id));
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
  azerty: {Q: 'A', W: 'Z', A: 'Q', Z: 'W', SEMICOLON: 'M', M: ','},
};

/** `name` when it is a known layout, the default otherwise. */
export function normalizeKeyLayout(name: unknown): KeyLayoutName {
  const value = String(name ?? '').trim().toLowerCase();
  return (KEY_LAYOUTS as readonly string[]).includes(value) ? (value as KeyLayoutName) : DEFAULT_KEY_LAYOUT;
}

/** Panel `keySet` with the labels of layout `name`. Same keys, same widths. */
export function keyLayoutRows(name: unknown, keySet?: unknown): typeof KEY_LAYOUT {
  const labels = LAYOUT_LABELS[normalizeKeyLayout(name)];
  return panelRows(keySet).map(row =>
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
