import {useEffect, useRef, type CSSProperties, type RefObject} from 'react';

import {t} from '../lib/i18n';
import {effectiveLook, keyLayoutColumns, keyLayoutRows, keysAt, type KeyInterval, type KeyPreset} from '../lib/keyLayout';
import {useStore} from '../state/store';

/**
 * The keys kept beside a clip, drawn over the video in time with it (#209).
 *
 * Imperative on purpose, like the editor engine: it follows the video's own
 * clock every frame, and a React render per frame would cost more than the
 * twenty attributes it changes.
 */
export function KeyOverlay({
  video,
  intervals,
  keySet,
}: {
  video: RefObject<HTMLVideoElement | null>;
  intervals: KeyInterval[];
  /** The panel the clip's keys were read for. Compact when unset. */
  keySet?: string;
}) {
  const root = useRef<HTMLDivElement>(null);
  const {state} = useStore();
  const hidden = (state.config?.overlay?.keys_hidden ?? []) as string[];
  // Which keyboard the labels are for, from Settings. QWERTY when unset.
  const layout = state.config?.overlay?.keys_layout;
  // The look in force now; a clip does not keep the look it was recorded with.
  const ov = (state.config?.overlay ?? {}) as Record<string, unknown>;
  const look = effectiveLook(
    ov.keys_look,
    (Array.isArray(ov.key_presets) ? ov.key_presets : []) as KeyPreset[],
    String(ov.keys_preset ?? 'standard'),
  );

  useEffect(() => {
    let frame = 0;
    const tick = () => {
      const el = video.current;
      const panel = root.current;
      if (el && panel) {
        const held = keysAt(intervals, el.currentTime);
        for (const cap of panel.querySelectorAll<HTMLElement>('[data-key]')) {
          const down = held.has(cap.dataset.key ?? '');
          if (down !== cap.hasAttribute('data-down')) cap.toggleAttribute('data-down', down);
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [video, intervals]);

  const rows = keyLayoutRows(layout, keySet);
  const columns = keyLayoutColumns(rows);
  return (
    <div
      className="key-overlay"
      ref={root}
      aria-label={t('viewer.keysAria')}
      role="img"
      data-pressed-only={look.pressed_only ? '' : undefined}
      data-position={String(ov.keys_position ?? 'bottom-left')}
      style={
        {
          '--cols': columns,
          '--panel-opacity': `${Math.round(look.panel_opacity * 100)}%`,
          '--key-opacity': look.key_opacity,
          '--key-radius': look.radius,
          '--key-gap': look.gap,
          '--key-label': look.label_size,
          '--key-fade': `${look.fade_ms}ms`,
          ...(look.panel_color ? {'--key-panel-colour': look.panel_color} : {}),
          ...(look.key_color ? {'--key-idle-colour': look.key_color} : {}),
          ...(look.held_color ? {'--key-held-colour': look.held_color} : {}),
          ...(look.text_color ? {'--key-text-colour': look.text_color} : {}),
        } as CSSProperties
      }
      data-wide={columns > 11 ? '' : undefined}>
      {rows.map((row, r) => (
        <div className="key-overlay-row" key={r} style={{gridTemplateColumns: `repeat(${columns}, 1fr)`}}>
          {row.map(([id, label, span], k) =>
            id === null || hidden.includes(id) ? (
              <span key={k} style={{gridColumn: `span ${span * 2}`}} />
            ) : (
              <span key={k} className="key-cap" data-key={id} style={{gridColumn: `span ${span * 2}`}}>
                {label}
              </span>
            ),
          )}
        </div>
      ))}
    </div>
  );
}
