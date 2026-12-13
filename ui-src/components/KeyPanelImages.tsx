import {useEffect, useRef, useState, type RefObject} from 'react';

import {api} from '../lib/api';
import {t} from '../lib/i18n';
import {keysAt, type KeyInterval} from '../lib/keyLayout';
import {useStore} from '../state/store';
import {resolveAccent} from '../theme/viceTheme';

type Box = {url: string; x: number; y: number; w: number; h: number};
export type KeyPanelRender = {frame: [number, number]; panel: Box; keys: Record<string, Box>};

/**
 * The keys kept beside a clip, drawn in the viewer from the very images an
 * export burns in (the daemon draws them with the saved overlay settings),
 * laid over the picture where the export puts them. What the viewer shows
 * is what an export gives, look, size and corner included.
 *
 * `onUnavailable` is called when the daemon cannot draw them, so the viewer
 * can fall back to its own panel.
 */
export function KeyPanelImages({
  video,
  slug,
  intervals,
  onUnavailable,
}: {
  video: RefObject<HTMLVideoElement | null>;
  slug: string;
  intervals: KeyInterval[];
  onUnavailable: () => void;
}) {
  const {state} = useStore();
  const [render, setRender] = useState<KeyPanelRender | null>(null);
  const [box, setBox] = useState<{left: number; top: number; width: number; height: number} | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const accent = resolveAccent(state.accent, state.customAccent, state.matugen).ramp.base;
  // Saving Settings changes the config; draw the panel again with it.
  const configKey = JSON.stringify(state.config?.overlay ?? {});

  useEffect(() => {
    let live = true;
    setRender(null);
    api
      .clipKeyPanel(slug, accent)
      .then(r => live && setRender(r))
      .catch(() => live && onUnavailable());
    return () => {
      live = false;
    };
  }, [slug, accent, configKey, onUnavailable]);

  // Where the picture sits inside the video element (letterboxed to fit).
  useEffect(() => {
    const el = video.current;
    if (!el) return;
    const place = () => {
      const parent = el.offsetParent as HTMLElement | null;
      const vw = el.videoWidth || render?.frame[0] || 16;
      const vh = el.videoHeight || render?.frame[1] || 9;
      const r = el.getBoundingClientRect();
      const p = parent?.getBoundingClientRect() ?? {left: 0, top: 0};
      const scale = Math.min(r.width / vw, r.height / vh);
      const width = vw * scale;
      const height = vh * scale;
      setBox({left: r.left - p.left + (r.width - width) / 2, top: r.top - p.top + (r.height - height) / 2, width, height});
    };
    place();
    const observer = new ResizeObserver(place);
    observer.observe(el);
    el.addEventListener('loadedmetadata', place);
    return () => {
      observer.disconnect();
      el.removeEventListener('loadedmetadata', place);
    };
  }, [video, render]);

  // Held keys follow the video's own clock, as the burned-in ones do.
  useEffect(() => {
    let frame = 0;
    const tick = () => {
      const el = video.current;
      const panel = root.current;
      if (el && panel) {
        const held = keysAt(intervals, el.currentTime);
        for (const img of panel.querySelectorAll<HTMLElement>('[data-key]')) {
          img.style.visibility = held.has(img.dataset.key ?? '') ? 'visible' : 'hidden';
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [video, intervals]);

  if (!render || !box) return null;
  const [fw, fh] = render.frame;
  const pos = (b: Box) => ({
    left: `${(b.x / fw) * 100}%`,
    top: `${(b.y / fh) * 100}%`,
    width: `${(b.w / fw) * 100}%`,
    height: `${(b.h / fh) * 100}%`,
  });
  return (
    <div
      ref={root}
      className="key-panel-images"
      aria-label={t('viewer.keysAria')}
      role="img"
      style={{left: box.left, top: box.top, width: box.width, height: box.height}}>
      <img src={render.panel.url} alt="" style={pos(render.panel)} />
      {Object.entries(render.keys).map(([key, b]) => (
        <img key={key} data-key={key} src={b.url} alt="" style={{...pos(b), visibility: 'hidden'}} />
      ))}
    </div>
  );
}
