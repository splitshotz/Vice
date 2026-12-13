import {useState} from 'react';

import {t} from '../../lib/i18n';
import {
  BUILTIN_PRESETS,
  KEY_LAYOUT_KEYBOARD,
  keyId,
  type KeyPreset,
  panelKeys,
  presetPanel,
} from '../../lib/keyLayout';
import {KeyCapture} from './KeyCapture';
import {Select, TextField} from './Fields';

/** Labels of the built-in presets, by id. */
function builtinLabel(id: string): string {
  return t(`settings.keyPreset_${id}`);
}

/** Keys offered in "Add from list": the whole keyboard block, in its order. */
const LISTED_KEYS: Array<[string, string]> = KEY_LAYOUT_KEYBOARD.flat().flatMap(([id, label]) =>
  id ? [[id, label || t('settings.keySpace')] as [string, string]] : [],
);

/** A name for a new preset that no other preset has. */
function freshName(base: string, taken: string[]): string {
  const lower = taken.map(n => n.toLowerCase());
  for (let n = 1; ; n += 1) {
    const name = n === 1 ? base : `${base} ${n}`;
    if (!lower.includes(name.toLowerCase()) && !(name.toLowerCase() in BUILTIN_PRESETS)) return name;
  }
}

/**
 * Picking a key preset, and making your own (#258): built-in ones are read
 * only and can be copied; your own can be renamed, deleted and have keys
 * added (press one, or pick from the list) or taken off (click it on the
 * panel below). Every change is saved straight away through `onChange`.
 */
export function KeyPresets({
  preset,
  presets,
  mouse,
  onChange,
  onUnsupported,
}: {
  preset: string;
  presets: KeyPreset[];
  mouse: boolean;
  onChange: (preset: string, presets: KeyPreset[]) => void;
  onUnsupported: () => void;
}) {
  const own = presets.find(p => p.name === preset) ?? null;
  const [draftName, setDraftName] = useState<string | null>(null);
  const names = presets.map(p => p.name);

  const options = [
    {
      group: t('settings.keyPresetsBuiltin'),
      options: Object.keys(BUILTIN_PRESETS).map(id => [id, builtinLabel(id)] as [string, string]),
    },
    ...(presets.length
      ? [{group: t('settings.keyPresetsOwn'), options: presets.map(p => [p.name, p.name] as [string, string])}]
      : []),
  ];

  const copy = () => {
    const builtin = BUILTIN_PRESETS[preset];
    const source = own ?? {name: '', base: builtin ?? 'compact', keys: panelKeys(presetPanel(preset, presets, false))};
    const name = freshName(own ? own.name : builtinLabel(preset), names);
    const next = [...presets, {name, base: source.base, keys: [...source.keys]}];
    onChange(name, next);
  };

  const fresh = () => {
    const name = freshName(t('settings.keyPresetNewName'), names);
    onChange(name, [...presets, {name, base: 'none', keys: []}]);
  };

  const rename = (value: string) => {
    if (!own) return;
    const name = value.trim().slice(0, 40);
    setDraftName(null);
    if (!name || name === own.name) return;
    if (names.some(n => n !== own.name && n.toLowerCase() === name.toLowerCase()) ||
        name.toLowerCase() in BUILTIN_PRESETS) {
      return;
    }
    onChange(name, presets.map(p => (p === own ? {...p, name} : p)));
  };

  const remove = () => {
    if (!own) return;
    onChange('standard', presets.filter(p => p !== own));
  };

  const addKey = (raw: string) => {
    if (!own) return;
    const id = keyId(raw);
    if (!id || own.keys.includes(id)) return;
    onChange(own.name, presets.map(p => (p === own ? {...p, keys: [...p.keys, id]} : p)));
  };

  return (
    <div className="key-presets">
      <div className="key-presets-row">
        <Select label={t('settings.keyPreset')} value={preset} onChange={id => onChange(id, presets)} options={options} />
        <button type="button" className="btn btn-quiet btn-sm" onClick={copy}>
          {t('settings.keyPresetCopy')}
        </button>
        <button type="button" className="btn btn-quiet btn-sm" onClick={fresh}>
          {t('settings.keyPresetNew')}
        </button>
      </div>
      {own ? (
        <div className="key-presets-row">
          <TextField
            label={t('settings.keyPresetName')}
            value={draftName ?? own.name}
            onChange={setDraftName}
          />
          <button
            type="button"
            className="btn btn-quiet btn-sm"
            disabled={draftName === null || draftName.trim() === own.name}
            onClick={() => rename(draftName ?? own.name)}>
            {t('settings.keyPresetRename')}
          </button>
          <button type="button" className="btn btn-quiet btn-sm" onClick={remove}>
            {t('settings.keyPresetDelete')}
          </button>
        </div>
      ) : null}
      {own ? (
        <div className="key-presets-row">
          <KeyCapture
            value=""
            compact
            idleLabel={t('settings.keyPresetAddKey')}
            onUnsupported={onUnsupported}
            onCapture={addKey}
          />
          <Select
            label={t('settings.keyPresetAddFromList')}
            value=""
            onChange={id => id && addKey(id)}
            options={[
              ['', t('settings.keyPresetAddFromList')],
              ...LISTED_KEYS.filter(([id]) => !own.keys.includes(id)),
            ]}
          />
        </div>
      ) : null}
      {own && !own.keys.length && !mouse ? (
        <span className="srow-note" data-tone="warning">
          {t('settings.keyPresetEmpty')}
        </span>
      ) : null}
    </div>
  );
}
