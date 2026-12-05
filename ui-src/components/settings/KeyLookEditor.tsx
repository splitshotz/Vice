import {t} from '../../lib/i18n';
import {lookOverrides, type KeyLook} from '../../lib/keyLayout';
import {Row, Slider, Toggle} from './Fields';

type Monitor = {id: string; label: string};

const COLOURS: Array<[keyof KeyLook, string]> = [
  ['panel_color', 'settings.keyLookPanelColor'],
  ['key_color', 'settings.keyLookKeyColor'],
  ['held_color', 'settings.keyLookHeldColor'],
  ['text_color', 'settings.keyLookTextColor'],
];

/**
 * How the key overlay looks: opacity, roundness, spacing, label size,
 * colours, showing only held keys, the fade, and which monitor it is on.
 * Every control starts at the overlay's own look; `onChange` gets only what
 * differs from it. When a preset of your own is picked it can carry a look
 * of its own instead of the overlay's.
 */
export function KeyLookEditor({
  look,
  ownPresetName,
  presetHasLook,
  onTogglePresetLook,
  onChange,
  monitor,
  monitors,
  onMonitor,
}: {
  /** The look being edited, the overlay's or the preset's. */
  look: KeyLook;
  ownPresetName: string | null;
  presetHasLook: boolean;
  onTogglePresetLook: (on: boolean) => void;
  onChange: (overrides: Partial<KeyLook>) => void;
  monitor: string;
  monitors: Monitor[];
  onMonitor: (id: string) => void;
}) {
  const set = (patch: Partial<KeyLook>) => onChange(lookOverrides({...look, ...patch}));
  const pct = (v: number) => `${v}%`;

  return (
    <>
      <p className="srow-note key-look-target" data-tone="accent">
        {ownPresetName && presetHasLook
          ? t('settings.keyLookEditingPreset', {name: ownPresetName})
          : t('settings.keyLookEditingOverlay')}
      </p>
      {ownPresetName ? (
        <Row label={t('settings.keyLookPerPreset')} help={t('settings.keyLookPerPresetHelp', {name: ownPresetName})}>
          <Toggle label={t('settings.keyLookPerPreset')} checked={presetHasLook} onChange={onTogglePresetLook} />
        </Row>
      ) : null}

      <Row label={t('settings.keyOverlayPanelOpacity')} help={t('settings.keyOverlayPanelOpacityHelp')}>
        <Slider
          label={t('settings.keyOverlayPanelOpacity')}
          value={Math.round(look.panel_opacity * 100)}
          min={0}
          max={100}
          step={5}
          onChange={v => set({panel_opacity: v / 100})}
          format={pct}
        />
      </Row>

      <Row label={t('settings.keyOverlayKeyOpacity')} help={t('settings.keyOverlayKeyOpacityHelp')}>
        <Slider
          label={t('settings.keyOverlayKeyOpacity')}
          value={Math.round(look.key_opacity * 100)}
          min={0}
          max={100}
          step={5}
          onChange={v => set({key_opacity: v / 100})}
          format={pct}
        />
      </Row>

      <Row label={t('settings.keyLookPressedOnly')} help={t('settings.keyLookPressedOnlyHelp')}>
        <Toggle
          label={t('settings.keyLookPressedOnly')}
          checked={look.pressed_only}
          onChange={pressed_only => set({pressed_only})}
        />
      </Row>

      <Row label={t('settings.keyLookFade')} help={t('settings.keyLookFadeHelp')}>
        <Slider
          label={t('settings.keyLookFade')}
          value={look.fade_ms}
          min={0}
          max={1500}
          step={10}
          onChange={fade_ms => set({fade_ms})}
          format={v => `${v} ms`}
        />
      </Row>

      <Row label={t('settings.keyLookRadius')}>
        <Slider
          label={t('settings.keyLookRadius')}
          value={Math.round(look.radius * 100)}
          min={0}
          max={200}
          step={10}
          onChange={v => set({radius: v / 100})}
          format={pct}
        />
      </Row>

      <Row label={t('settings.keyLookGap')}>
        <Slider
          label={t('settings.keyLookGap')}
          value={Math.round(look.gap * 100)}
          min={0}
          max={300}
          step={10}
          onChange={v => set({gap: v / 100})}
          format={pct}
        />
      </Row>

      <Row label={t('settings.keyLookLabelSize')}>
        <Slider
          label={t('settings.keyLookLabelSize')}
          value={Math.round(look.label_size * 100)}
          min={50}
          max={200}
          step={10}
          onChange={v => set({label_size: v / 100})}
          format={pct}
        />
      </Row>

      <Row label={t('settings.keyLookColors')} stack help={t('settings.keyLookColorsHelp')}>
        <div className="key-look-colours">
          {COLOURS.map(([name, label]) => {
            const value = String(look[name] ?? '');
            return (
              <label key={name} className="key-look-colour">
                <span>{t(label)}</span>
                <input
                  type="color"
                  value={value || '#8ab9f3'}
                  data-theme={value ? undefined : ''}
                  aria-label={t(label)}
                  onChange={e => set({[name]: e.target.value.toLowerCase()} as Partial<KeyLook>)}
                />
                <button
                  type="button"
                  className="btn btn-quiet btn-sm"
                  disabled={!value}
                  onClick={() => set({[name]: ''} as Partial<KeyLook>)}>
                  {value ? t('settings.keyLookColorReset') : t('settings.keyLookColorTheme')}
                </button>
              </label>
            );
          })}
        </div>
      </Row>

      <Row
        label={t('settings.keyLookMonitor')}
        help={t('settings.keyLookMonitorHelp')}
        note={monitors.length ? null : {text: t('settings.keyLookMonitorNone'), tone: 'plain'}}>
        <div className="select-wrap">
          <select
            className="select"
            value={monitor}
            aria-label={t('settings.keyLookMonitor')}
            onChange={e => onMonitor(e.target.value)}>
            <option value="">{t('settings.keyLookMonitorAuto')}</option>
            {monitors.map(m => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
            {monitor && !monitors.some(m => m.id === monitor) ? <option value={monitor}>{monitor}</option> : null}
          </select>
        </div>
      </Row>
    </>
  );
}

