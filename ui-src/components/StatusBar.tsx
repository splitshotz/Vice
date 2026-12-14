import {useEffect, useRef, useState} from 'react';

import {useStore, type StatusTone} from '../state/store';
import {formatDuration} from '../lib/format';
import {useExitTransition} from '../lib/exit';
import {IconCheck, IconWarning} from './Icons';
import {t} from '../lib/i18n';

type Line = {kind: string; tone: StatusTone; title?: string; detail?: string; timer?: boolean};

/**
 * Recorder notices: saving, saved, errors, and the session clock. Nothing is
 * shown while the buffer simply runs. A save can still fail after the hotkey
 * sounds (#154), so a notice stays up for its hold time and can be replaced by
 * the correction rather than fading before it arrives.
 */
export function StatusBar() {
  const {state} = useStore();
  const {status, event, sessionStartedAt, loadError} = state;

  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!sessionStartedAt) {
      setElapsed(0);
      return;
    }
    const tick = () => setElapsed(Math.floor((Date.now() - sessionStartedAt) / 1000));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [sessionStartedAt]);

  const lines: Line[] = [];
  if (loadError) {
    lines.push({kind: 'error', tone: 'error', title: t('island.cannotReach'), detail: loadError});
  } else if (status.session_active) {
    lines.push({kind: 'session', tone: 'live', title: t('island.sessionRecording'), detail: formatDuration(elapsed), timer: true});
  }
  if (event) {
    // "Session recording" arrives as an event too; the clock already says it.
    const repeat = lines.some(l => l.title === event.title);
    if (!repeat || event.detail) {
      lines.push({kind: event.kind, tone: event.tone, title: repeat ? undefined : event.title, detail: event.detail});
    }
  }

  // Keep the last lines on screen while the notice slides away.
  const shown = useRef<Line[]>(lines);
  if (lines.length) shown.current = lines;
  const {mounted, closing} = useExitTransition(lines.length > 0, 240);

  return (
    <div role="status" aria-atomic="true" className="recorder-status">
      {mounted ? (
        <div className="recorder-notice" data-closing={closing || undefined}>
          {shown.current.map((line, i) => (
            <div key={i} className="recorder-line" data-tone={line.tone} data-kind={line.kind}>
              {line.kind === 'saving' ? <span className="saving-spinner" aria-hidden="true" /> : null}
              {line.kind === 'saved' ? <IconCheck size={16} /> : null}
              {line.kind === 'error' ? <IconWarning size={17} /> : null}
              {line.kind === 'session' ? <span className="recorder-mark" aria-hidden="true" /> : null}
              <span>
                {line.title ? <strong>{line.title}</strong> : null}
                {line.detail ? <span role={line.timer ? 'timer' : undefined}>{line.detail}</span> : null}
              </span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
