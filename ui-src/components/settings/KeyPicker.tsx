import type {CSSProperties} from 'react';

import {t} from '../../lib/i18n';
import {keyLayoutColumns, keyLayoutRows} from '../../lib/keyLayout';

/**
 * The overlay's panel, where a click takes a key off it or puts it back
 * (#258). The last key cannot go, since an empty panel is never what was meant.
 */
export function KeyPicker({
  hidden,
  layout,
  keySet,
  onChange,
  onRemove,
}: {
  hidden: string[];
  /** Which keyboard the labels are for. QWERTY when unset. */
  layout?: string;
  /** Which panel, compact or full. Compact when unset. */
  keySet?: string;
  onChange: (next: string[]) => void;
  /** A user preset: a click takes the key out of the preset instead. */
  onRemove?: (id: string) => void;
}) {
  const rows = keyLayoutRows(layout, keySet);
  const columns = keyLayoutColumns(rows);
  const allKeys = rows.flat().flatMap(([id]) => (id ? [id] : []));
  const lastOne = allKeys.filter(id => !hidden.includes(id)).length <= 1;
  return (
    <div
      className="key-picker"
      role="group"
      aria-label={t('settings.keyOverlayKeys')}
      style={{'--cols': columns} as CSSProperties}>
      {rows.map((row, r) => (
        <div className="key-picker-row" key={r} style={{gridTemplateColumns: `repeat(${columns}, 1fr)`}}>
          {row.map(([id, label, span], k) => {
            if (id === null) return <span key={k} style={{gridColumn: `span ${span * 2}`}} />;
            const on = !hidden.includes(id);
            return (
              <button
                key={k}
                type="button"
                className="key-picker-key"
                style={{gridColumn: `span ${span * 2}`}}
                aria-pressed={on}
                aria-label={label || t('settings.keySpace')}
                disabled={!onRemove && on && lastOne}
                title={onRemove ? t('settings.keyPresetRemoveKey') : undefined}
                onClick={() =>
                  onRemove ? onRemove(id) : onChange(on ? [...hidden, id] : hidden.filter(key => key !== id))
                }>
                {label}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
