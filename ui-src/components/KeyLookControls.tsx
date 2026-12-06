import {useEffect, useRef, useState} from 'react';

import {api} from '../lib/api';
import {t} from '../lib/i18n';
import {DEFAULT_KEY_LOOK, type KeyLook} from '../lib/keyLayout';
import {ACCENT_NAMES, ACCENTS} from '../theme/accents';
import {KeyOverlay} from './KeyOverlay';

/** The viewer's overlay width at scale 1, and the room the preview has. */
const VIEWER_KEYS_WIDTH = 260;
const PREVIEW_WIDTH = 280;

/**
 * Size and colour for a clip's keys, shown beside a live preview. The same
 * controls serve the viewer (one clip) and the editor export (every clip with
 * keys in the edit), so the look a clip is shown in is the one it exports in.
 */
export function KeyLookControls({
  look,
  onChange,
}: {
  look: KeyLook;
  onChange: (next: KeyLook) => void;
}) {
  const noVideo = useRef<HTMLVideoElement>(null);
  const percent = Math.round(look.scale * 100);
  // The overlay is drawn at the viewer's width, so a large size is shrunk to
  // fit the popover. Every size keeps its ratio to the others.
  const previewFit = Math.min(1, PREVIEW_WIDTH / (VIEWER_KEYS_WIDTH * look.scale));

  return (
    <div className="key-look">
      <div className="key-look-preview">
        <div className="key-look-stage" style={{transform: `scale(${previewFit})`}}>
          <KeyOverlay video={noVideo} intervals={[]} look={look} />
        </div>
      </div>
      <label className="key-look-size">
        <span>
          {t('keyLook.size')} <b className="mono">{percent}%</b>
        </span>
        <input
          type="range"
          min={50}
          max={200}
          step={10}
          value={percent}
          onChange={e => onChange({...look, scale: Number(e.target.value) / 100})}
        />
      </label>
      <div className="key-look-colour" role="group" aria-label={t('keyLook.colour')}>
        <button
          type="button"
          className="key-look-swatch key-look-app"
          aria-pressed={look.accent === null}
          data-active={look.accent === null || undefined}
          onClick={() => onChange({...look, accent: null})}>
          {t('keyLook.appAccent')}
        </button>
        {ACCENT_NAMES.map(name => (
          <button
            key={name}
            type="button"
            className="key-look-swatch"
            title={t(`accents.${name}`)}
            aria-label={t(`accents.${name}`)}
            aria-pressed={look.accent === name}
            data-active={look.accent === name || undefined}
            style={{background: ACCENTS[name].base}}
            onClick={() => onChange({...look, accent: name})}
          />
        ))}
      </div>
    </div>
  );
}

/**
 * The look for an edit's clips, edited once. It shows the first clip's look
 * and writes the change to every clip with keys in the edit, so the viewer
 * and the export agree afterwards.
 */
export function KeyLookForClips({slugs}: {slugs: string[]}) {
  const [look, setLook] = useState<KeyLook | null>(null);
  const group = slugs.join('|');

  useEffect(() => {
    let live = true;
    void Promise.all(
      slugs.map(slug =>
        api
          .clipKeys(slug)
          .then(found => found.look ?? DEFAULT_KEY_LOOK)
          .catch(err => {
            console.debug('Loading a clip look failed', err);
            return DEFAULT_KEY_LOOK;
          }),
      ),
    ).then(looks => live && setLook(looks[0] ?? DEFAULT_KEY_LOOK));
    return () => {
      live = false;
    };
    // Keyed on the joined slugs, so a fresh array of the same clips does not refetch.
  }, [group]);

  if (!look) return null;

  const change = (next: KeyLook) => {
    setLook(next);
    for (const slug of slugs) {
      void api.setClipKeyLook(slug, next).catch(err => console.debug('Saving a clip look failed', err));
    }
  };

  return (
    <div className="ed-export-look">
      <span>{t('editor.keysLook')}</span>
      <KeyLookControls look={look} onChange={change} />
      <p className="ed-export-note">{t('editor.keysLookNote')}</p>
    </div>
  );
}
