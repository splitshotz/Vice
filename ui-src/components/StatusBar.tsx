import {useEffect, useState} from 'react';

import {useStore, type StatusTone} from '../state/store';
import {formatDuration} from '../lib/format';
import {IconCheck, IconWarning} from './Icons';
import {t} from '../lib/i18n';

export function StatusBar() {
  const {state} = useStore();
  const {status, event, sessionStartedAt, ready, loadError} = state;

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

  const bufferSeconds = (state.config?.recording?.buffer_duration as number | undefined) ?? null;

  let tone: StatusTone = 'neutral';
  let title: string;
  let detail: string | undefined;
  let kind: 'idle' | 'buffer' | 'session' | 'error' = 'idle';

  if (loadError) {
    kind = 'error';
    tone = 'error';
    title = t('island.cannotReach');
    detail = loadError;
  } else if (!ready) {
    kind = 'idle';
    title = t('island.starting');
  } else if (status.ready === false && status.recorder_error) {
    kind = 'error';
    tone = 'error';
    title = t('island.notRecording');
    detail = t('island.keepsRetrying');
  } else if (status.session_active) {
    kind = 'session';
    tone = 'live';
    title = t('island.sessionRecording');
    detail = formatDuration(elapsed);
  } else if (status.recording) {
    kind = 'buffer';
    tone = 'accent';
    title = t('island.bufferRunning');
    detail = bufferSeconds ? formatDuration(bufferSeconds, true) : undefined;
  } else {
    kind = 'idle';
    title = t('island.notRecording');
  }

  // A save can still fail after the hotkey sounds. Keep the live state and
  // the result independent so neither interrupts the session clock.
  const repeat = event?.title === title && Boolean(event.detail);
  return (
    <div className="recorder-status">
      <div className="recorder-state" data-tone={tone} data-state={kind}>
        {kind === 'error' ? <IconWarning size={17} /> : <span className="recorder-mark" aria-hidden="true" />}
        <span role="status">{title}</span>
        {detail ? <span role={kind === 'session' ? 'timer' : undefined}>{detail}</span> : null}
      </div>
      <div role="status" aria-atomic="true" className="recorder-notices">
        {event ? (
          <div key={event.id} className="recorder-notice" data-tone={event.tone} data-kind={event.kind}>
            {event.kind === 'saving' ? <span className="saving-spinner" aria-hidden="true" /> : null}
            {event.kind === 'saved' ? <IconCheck size={16} /> : null}
            {event.kind === 'error' ? <IconWarning size={17} /> : null}
            <span>
              {!repeat ? <strong>{event.title}</strong> : null}
              {event.detail ? <span>{event.detail}</span> : null}
            </span>
          </div>
        ) : null}
      </div>
    </div>
  );
}
