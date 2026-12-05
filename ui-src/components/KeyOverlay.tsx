import {useEffect, useRef, type CSSProperties, type RefObject} from 'react';

import {t} from '../lib/i18n';
import {keyLayoutColumns, keyLayoutRows, keysAt, type KeyInterval} from '../lib/keyLayout';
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
      style={
        {
          '--cols': columns,
          '--panel-opacity': `${Math.round(Number(state.config?.overlay?.keys_panel_opacity ?? 0.88) * 100)}%`,
          '--key-opacity': Number(state.config?.overlay?.keys_key_opacity ?? 1),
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
