import {useEffect, useState, type ReactNode} from 'react';

import {api} from '../lib/api';
import {IS_NATIVE, keepRunning, pauseAllMedia, quitVice} from '../lib/env';
import {Tutorial} from './Tutorial';
import {WhatsNew} from './WhatsNew';
import {latestNotedVersion, notesFor} from '../lib/whatsNew';
import {UpdateNotice} from './UpdateNotice';
import {IconMinimize, IconPower} from './Icons';
import {useStore} from '../state/store';
import {SideNav} from './SideNav';
import {StatusBar} from './StatusBar';
import {Banners} from './Banners';
import {t} from '../lib/i18n';

/** Matches --melt in shell.css. The arcs are drawn at this size. */
const MELT = 32;

/**
 * The window frame: navigation on the left, content on the right, and one
 * divider between them that curves outward at each end.
 *
 * Responsive contract: the full frame above 900px. At 900px and below the
 * navigation collapses to a rail and the melt is dropped, because there is no
 * longer a wide side for the curve to melt into.
 */
export function AppFrame({children}: {children: ReactNode}) {
  const {state} = useStore();
  const quitHidden = state.view === 'editor' || state.view === 'settings';
  const [tutorial, setTutorial] = useState(false);
  const [updateOpen, setUpdateOpen] = useState(false);
  const [whatsNew, setWhatsNew] = useState<string | null>(null);
  const version = state.status.version;

  // X with close-to-tray hides the window without going through Minimize.
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') pauseAllMedia();
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, []);
  // First run only. The flag is kept on the daemon as well as locally,
  // because the native window's localStorage does not survive a restart on
  // every QtWebEngine build, which made the tutorial reappear every launch.
  useEffect(() => {
    if (localStorage.getItem('vice_tutorial_shown')) return;
    let cancelled = false;
    void api
      .getAppState()
      .then(s => {
        if (cancelled) return;
        if (s.tutorial_seen) localStorage.setItem('vice_tutorial_shown', '1');
        else setTutorial(true);
      })
      .catch(() => !cancelled && setTutorial(true));
    return () => {
      cancelled = true;
    };
  }, []);

  // The first launch after an update shows that release's notes, once. A new
  // install skips them: the tutorial covers the same ground, and finishing it
  // records this version as seen. Kept on the daemon as well as locally for
  // the same reason as the tutorial flag.
  useEffect(() => {
    if (!version || !notesFor(version)) return;
    if (localStorage.getItem('vice_whats_new_seen') === version) return;
    let cancelled = false;
    void api
      .getAppState()
      .then(s => {
        if (cancelled) return;
        if (s.whats_new_seen === version) {
          localStorage.setItem('vice_whats_new_seen', version);
          return;
        }
        const returning = Boolean(s.tutorial_seen) || Boolean(localStorage.getItem('vice_tutorial_shown'));
        if (returning) setWhatsNew(version);
      })
      .catch(err => console.debug('Could not read whether these notes were seen', err));
    return () => {
      cancelled = true;
    };
  }, [version]);

  const closeWhatsNew = () => {
    if (whatsNew === version && version) {
      localStorage.setItem('vice_whats_new_seen', version);
      void api.setAppState({whats_new_seen: version}).catch(err => {
        console.debug('Recording that the notes were seen failed', err);
      });
    }
    setWhatsNew(null);
  };

  const notedVersion = notesFor(version) ? version : latestNotedVersion();

  return (
    <div className="frame">
      <SideNav
        onShowTutorial={() => setTutorial(true)}
        onShowUpdate={() => setUpdateOpen(true)}
        onShowWhatsNew={notedVersion ? () => setWhatsNew(notedVersion) : undefined}
      />
      <Melt />
      <div className="frame-main">
        <div className="frame-content">
          <Banners />
          {children}
        </div>
        <StatusBar />
        {IS_NATIVE ? <QuitRow hidden={quitHidden} /> : null}
      </div>
      <Tutorial open={tutorial} onClose={() => setTutorial(false)} />
      <UpdateNotice forceOpen={updateOpen} onClose={() => setUpdateOpen(false)} />
      <WhatsNew version={whatsNew} open={whatsNew !== null} onClose={closeWhatsNew} />
    </div>
  );
}

/**
 * The divider. Two quarter arcs and a straight run between them.
 *
 * Each arc leaves the frame edge horizontally and arrives at the divider
 * vertically, so the tangents match at both ends and neither joint reads as a
 * corner. The stroke fades out as it approaches the edge, which is what makes
 * it melt rather than simply stop; the tint underneath does not fade, so there
 * is no seam where the navigation surface meets the straight run.
 */
function Melt() {
  return (
    <div className="melt-group" aria-hidden="true">
      <svg width="0" height="0" className="melt-defs">
        <defs>
          <linearGradient id="vice-melt-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0" />
            <stop offset=".55" stopColor="#fff" stopOpacity=".05" />
            <stop offset="1" stopColor="#fff" stopOpacity=".10" />
          </linearGradient>
        </defs>
      </svg>

      <div className="melt melt-top">
        <MeltArc />
      </div>
      <div className="melt-line" />
      <div className="melt melt-bottom">
        <MeltArc />
      </div>
    </div>
  );
}

function MeltArc() {
  return (
    <svg width={MELT} height={MELT} viewBox={`0 0 ${MELT} ${MELT}`}>
      <path
        d={`M${MELT} 0 A${MELT} ${MELT} 0 0 0 0 ${MELT} L0 0 Z`}
        fill="var(--vice-nav-tint)"
      />
      <path
        d={`M${MELT} 0 A${MELT} ${MELT} 0 0 0 0 ${MELT}`}
        fill="none"
        stroke="url(#vice-melt-fade)"
        strokeWidth="1"
      />
    </svg>
  );
}

/**
 * Native only. Closing the window leaves the daemon recording, which is the
 * point, so the two outcomes are named rather than left to a close button.
 */
function QuitRow({hidden}: {hidden: boolean}) {
  return (
    <div className="quit-row" data-hidden={hidden || undefined} inert={hidden || undefined}>
      <button type="button" className="quit-btn" onClick={keepRunning}>
        <IconMinimize size={14} />
        <span>{t('frame.minimize')}</span>
      </button>
      <button
        type="button"
        className="quit-btn quit-btn-danger"
        onClick={() => {
          if (window.confirm(t('frame.quitConfirm'))) {
            quitVice();
          }
        }}>
        <IconPower size={14} />
        <span>{t('frame.quit')}</span>
      </button>
    </div>
  );
}
