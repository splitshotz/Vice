import {useState} from 'react';

import {api} from '../lib/api';
import {useStore} from '../state/store';
import {Modal} from '../components/Modal';
import {formatDuration} from '../lib/format';
import {t} from '../lib/i18n';
import {IconCheck} from './Icons';
import {KeyCapture} from './settings/KeyCapture';
import {Slider} from './settings/Fields';
import {ACCENTS, ACCENT_NAMES, type AccentName} from '../theme/accents';

/** Titles in page order, so the dot row and the header cannot disagree. */
const PAGES = [
  'tutorial.pickColour',
  'tutorial.startClipping',
  'tutorial.bufferTitle',
  'tutorial.playlistsTitle',
  'tutorial.shareTitle',
  'tutorial.moreTitle',
];

/**
 * The first-run quick start. Picking an accent comes first, because it retints
 * the window underneath the modal, so the rest of the tutorial is read in the
 * colours the user just chose rather than in defaults they have not agreed to
 * yet.
 *
 * The two pages after it are the only settings a new user has to have an
 * opinion about, and they are set here rather than described, because a
 * tutorial that says where a control is has still left the work undone. Every
 * change persists as it is made: the modal has no Save.
 *
 * The copy carries the user's own hotkeys and clip length rather than the
 * defaults, so nothing on screen is wrong for the person reading it.
 */
export function Tutorial({open, onClose}: {open: boolean; onClose: () => void}) {
  const {state, dispatch, hotkey, notify, saveConfig} = useStore();
  const [page, setPage] = useState(1);
  const duration = (state.config?.recording?.clip_duration as number | undefined) ?? 20;
  const buffer = (state.config?.recording?.buffer_duration as number | undefined) ?? 60;
  const clipDuration = (state.config?.recording?.clip_duration as number | undefined) ?? 20;
  const clipKey = (state.config?.hotkeys?.clip as string | undefined) ?? '';
  const shotKey = (state.config?.hotkeys?.screenshot as string | undefined) ?? '';
  const accent = state.accent;

  // Same behaviour as the Settings picker: applied at once, saved locally, and
  // pushed to the daemon so shared clips carry the colour too.
  const setAccent = (name: AccentName) => {
    dispatch({type: 'setAccent', accent: name});
    localStorage.setItem('vice-theme', name);
    void api
      .saveConfig({sharing: {embed_color: ACCENTS[name].base}})
      .catch(err => console.debug('Saving the embed colour failed', err));
  };

  const persist = (patch: Record<string, Record<string, unknown>>) => {
    void saveConfig(patch).catch((err: Error) =>
      notify({
        kind: 'error',
        title: t('tutorial.errSave'),
        detail: err.message,
        tone: 'error',
        holdMs: 7000,
      }),
    );
  };

  const finish = () => {
    // Stored on the daemon as well as locally: the native window's
    // localStorage does not survive a restart on every QtWebEngine build,
    // which made the tutorial reappear on every launch.
    localStorage.setItem('vice_tutorial_shown', '1');
    void api.setAppState({tutorial_seen: true}).catch(err => {
      console.debug('Recording that the tutorial was seen failed', err);
    });
    setPage(1);
    onClose();
  };

  const unsupported = () =>
    notify({kind: 'error', title: t('settings.keyUnsupported'), tone: 'error', holdMs: 4000});

  return (
    <Modal
      open={open}
      title={t(PAGES[page - 1])}
      wide
      onClose={finish}
      footer={
        <>
          <span className="tut-dots" aria-hidden="true">
            {PAGES.map((key, i) => (
              <i key={key} data-active={page === i + 1 || undefined} />
            ))}
          </span>
          {page > 1 ? (
            <button type="button" className="btn btn-quiet" onClick={() => setPage(page - 1)}>
              {t('tutorial.back')}
            </button>
          ) : null}
          {page < PAGES.length ? (
            <button type="button" className="btn" onClick={() => setPage(page + 1)}>
              {t('tutorial.next')}
            </button>
          ) : (
            <button type="button" className="btn" onClick={finish}>
              {t('tutorial.gotIt')}
            </button>
          )}
        </>
      }>
      {page === 1 ? (
        <>
          <p>{t('tutorial.colourBody')}</p>
          <div className="tut-accents">
            {ACCENT_NAMES.map(name => (
              <button
                key={name}
                type="button"
                className="swatch swatch-lg"
                data-active={accent === name || undefined}
                style={{background: ACCENTS[name].base}}
                title={t(`accents.${name}`)}
                aria-label={t('tutorial.accentLabel', {name: t(`accents.${name}`)})}
                aria-pressed={accent === name}
                onClick={() => setAccent(name)}>
                {accent === name ? <IconCheck size={16} /> : null}
              </button>
            ))}
          </div>
        </>
      ) : page === 2 ? (
        <>
          <p>{t('tutorial.quickStartBody')}</p>
          <div className="tut-steps">
            <Step badge={hotkey} title={t('tutorial.saveLast', {duration})}>
              {t('tutorial.saveLastHelp', {hotkey})}
            </Step>
            <Step badge={`·${hotkey}·`} title={t('tutorial.sessionTitle', {hotkey})}>
              {t('tutorial.sessionHelp')}
            </Step>
          </div>

          <div className="tut-keys">
            <label className="tut-key">
              <span>{t('tutorial.clipKeyLabel')}</span>
              <KeyCapture
                value={clipKey}
                onUnsupported={unsupported}
                onCapture={key => persist({hotkeys: {clip: key}})}
              />
            </label>
            <label className="tut-key">
              <span>{t('tutorial.screenshotKeyLabel')}</span>
              <KeyCapture
                value={shotKey}
                onUnsupported={unsupported}
                onCapture={key => persist({hotkeys: {screenshot: key}})}
              />
            </label>
          </div>
          <p className="tut-note">{t('tutorial.screenshotKeyNote')}</p>
        </>
      ) : page === 3 ? (
        <>
          <p>{t('tutorial.bufferBody')}</p>
          <div className="tut-buffer">
            <Slider
              label={t('tutorial.bufferLabel')}
              value={clipDuration}
              min={5}
              max={300}
              step={5}
              // The buffer is what a clip is cut out of, so it is pushed up to
              // match rather than left behind where the daemon would clamp the
              // clip back down without saying so.
              onChange={next =>
                persist({
                  recording: {clip_duration: next, buffer_duration: Math.max(buffer, next)},
                })
              }
              format={v => formatDuration(v, true)}
            />
          </div>
          <p className="tut-note">
            {t('tutorial.bufferNote', {buffer: formatDuration(Math.max(buffer, clipDuration), true)})}
          </p>
        </>
      ) : page === 4 ? (
        <>
          <p>{t('tutorial.playlistsBody')}</p>
          <div className="tut-steps">
            <Step badge={t('tutorial.badgeClip')} title={t('tutorial.reviewTitle')}>
              {t('tutorial.reviewHelp')}
            </Step>
            <Step badge={t('tutorial.badgeEdit')} title={t('tutorial.editorTitle')}>
              {t('tutorial.editorHelp')}
            </Step>
            <Step badge={t('tutorial.badgeAuto')} title={t('tutorial.autoTitle')}>
              {t('tutorial.autoHelp')}
            </Step>
            <Step badge={t('tutorial.badgeNew')} title={t('tutorial.customTitle')}>
              {t('tutorial.customHelp')}
            </Step>
          </div>
        </>
      ) : page === 5 ? (
        <>
          <p>{t('tutorial.shareBody')}</p>
          <div className="tut-steps">
            <Step badge={t('tutorial.badgeLink')} title={t('tutorial.linkTitle')}>
              {t('tutorial.linkHelp')}
            </Step>
            <Step badge={t('tutorial.badgeTunnel')} title={t('tutorial.tunnelTitle')}>
              {t('tutorial.tunnelHelp')}
            </Step>
          </div>
        </>
      ) : (
        <>
          <p>{t('tutorial.moreBody')}</p>
          <div className="tut-steps">
            <Step badge={t('tutorial.badgeRec')} title={t('tutorial.recTitle')}>
              {t('tutorial.recHelp')}
            </Step>
            <Step badge={t('tutorial.badgeBg')} title={t('tutorial.backgroundTitle')}>
              {t('tutorial.backgroundHelp')}
            </Step>
            <Step badge={t('tutorial.badgeSafe')} title={t('tutorial.safeTitle')}>
              {t('tutorial.safeHelp')}
            </Step>
          </div>
        </>
      )}
    </Modal>
  );
}

function Step({
  badge,
  title,
  children,
}: {
  badge: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="tut-step">
      <span className="tut-badge mono">{badge}</span>
      <div>
        <b>{title}</b>
        <span>{children}</span>
      </div>
    </div>
  );
}
