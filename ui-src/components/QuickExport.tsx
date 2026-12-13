import {useEffect, useRef, useState} from 'react';

import {api} from '../lib/api';
import {t} from '../lib/i18n';
import {type Clip} from '../lib/types';
import {onWsMessage} from '../lib/ws';
import {useStore} from '../state/store';
import {resolveAccent} from '../theme/viceTheme';

/**
 * Export in the clip viewer: the clip as it is now (after a trim, say)
 * through the editor's own export into a new clip, with the keys pressed
 * burned in when it has saved keys, without opening the editor. The
 * original is left as it is.
 */
export function QuickExport({
  clip,
  duration,
  notify,
}: {
  clip: Clip;
  /** The length the player reports, for a clip the library has not probed. */
  duration: number;
  notify: (title: string, detail?: string, tone?: 'accent' | 'error') => void;
}) {
  const {state, refreshClips} = useStore();
  const [phase, setPhase] = useState<'closed' | 'form' | 'busy' | 'done'>('closed');
  const [keys, setKeys] = useState(true);
  const [progress, setProgress] = useState(0);
  const [exported, setExported] = useState<string | null>(null);
  const job = useRef<string | null>(null);

  // Another clip in the viewer starts over; a running export keeps going and
  // still lands in the library.
  useEffect(() => {
    if (!job.current) setPhase('closed');
    setExported(null);
  }, [clip.slug]);

  useEffect(
    () =>
      onWsMessage(raw => {
        const msg = raw as {type?: string; job_id?: string; progress?: number; path?: string; error?: string};
        if (!msg.type?.startsWith('export_') || msg.job_id !== job.current) return;
        if (msg.type === 'export_progress') {
          setProgress(Math.min(100, Math.round((msg.progress ?? 0) * 100)));
        } else if (msg.type === 'export_done') {
          job.current = null;
          const slug = (msg.path ?? '').split('/').pop()?.replace(/\.mp4$/i, '') || null;
          setExported(slug);
          setPhase('done');
          notify(t('viewer.exported'), slug ?? undefined, 'accent');
          void refreshClips();
        } else if (msg.type === 'export_error') {
          job.current = null;
          setPhase('form');
          notify(t('viewer.exportFailed'), msg.error, 'error');
        }
      }),
    [notify, refreshClips],
  );

  const start = async () => {
    const dur = Math.max(0.1, Number(clip.duration) || duration || 0);
    // The project the editor would build for this one clip: its picture on
    // V1, its sound on A1, and the empty text track every project has.
    const item = {trackId: 'V1', clipId: clip.slug, start: 0, dur, offset: 0};
    const project = {
      version: 1,
      tracks: [
        {id: 'T1', type: 'text', label: 'T1'},
        {id: 'V1', type: 'video', label: 'V1'},
        {id: 'A1', type: 'audio', label: 'A1'},
      ],
      items: [
        {id: 'qv', kind: 'clip', ...item, muted: true},
        {id: 'qa', kind: 'audio', ...item, trackId: 'A1', audioStream: 0, volume: 1, muted: false},
      ],
    };
    try {
      const result = (await api.startExport({
        project,
        location: 'library',
        add_to_library: true,
        accent: resolveAccent(state.accent, state.customAccent, state.matugen).ramp.base,
        keys: Boolean(clip.keys) && keys,
      })) as {ok?: boolean; job_id?: string; error?: string; errors?: string[]};
      if (result.ok === false || !result.job_id) {
        throw new Error(result.error || result.errors?.[0] || t('viewer.exportFailed'));
      }
      job.current = result.job_id;
      setProgress(0);
      setPhase('busy');
    } catch (err) {
      notify(t('viewer.exportFailed'), (err as Error).message, 'error');
    }
  };

  return (
    <span className="quick-export">
      <button
        type="button"
        className={phase === 'closed' ? 'btn btn-quiet btn-sm' : 'btn btn-sm'}
        title={t('viewer.exportHelp')}
        aria-expanded={phase !== 'closed'}
        onClick={() => setPhase(phase === 'closed' || phase === 'done' ? 'form' : phase === 'form' ? 'closed' : phase)}>
        {phase === 'busy' ? t('viewer.exporting', {percent: progress}) : t('viewer.export')}
      </button>
      {phase === 'form' || phase === 'done' ? (
        <span className="quick-export-pop" role="dialog" aria-label={t('viewer.export')}>
          {phase === 'form' ? (
            <>
              <span className="quick-export-what">{t('viewer.exportWhat')}</span>
              {/* Always there, so the choice never seems to have vanished; off
                  and explained when the clip has no keys to burn in. */}
              <label
                className="quick-export-keys"
                data-off={clip.keys ? undefined : ''}
                title={clip.keys ? undefined : t('viewer.noKeyData')}>
                <input
                  type="checkbox"
                  checked={Boolean(clip.keys) && keys}
                  disabled={!clip.keys}
                  onChange={e => setKeys(e.target.checked)}
                />
                {t('editor.exportKeys')}
              </label>
              {clip.keys ? null : <span className="quick-export-hint">{t('viewer.noKeyData')}</span>}
              <span className="quick-export-row">
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => setPhase('closed')}>
                  {t('common.cancel')}
                </button>
                <button type="button" className="btn btn-sm" onClick={() => void start()}>
                  {t('viewer.exportStart')}
                </button>
              </span>
            </>
          ) : (
            <>
              <span className="quick-export-what">{t('viewer.exportedAs', {name: exported ?? ''})}</span>
              {exported ? (
                <span className="quick-export-row">
                  <button
                    type="button"
                    className="btn btn-quiet btn-sm"
                    onClick={() => void api.revealClip(exported).catch(() => undefined)}>
                    {t('viewer.exportReveal')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      void api
                        .copyClipFile(exported)
                        .then(() => notify(t('viewer.exportCopied'), exported, 'accent'))
                        .catch(err => notify(t('viewer.exportCopyFailed'), (err as Error).message, 'error'))
                    }>
                    {t('viewer.exportCopy')}
                  </button>
                </span>
              ) : null}
            </>
          )}
        </span>
      ) : null}
    </span>
  );
}
