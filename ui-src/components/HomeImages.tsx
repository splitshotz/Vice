import {useMemo} from 'react';

import {comboLabel} from '../lib/format';
import {t} from '../lib/i18n';
import {useImageActions} from '../state/imageActions';
import {useStore} from '../state/store';
import {ImageCard} from './ImageCard';
import {OverlayPortal} from './OverlayPortal';

export function HomeImages() {
  const {state, dispatch} = useStore();
  const preview = useMemo(() => state.images.slice(0, 4), [state.images]);
  const {actions, overlays} = useImageActions(preview);
  const bound = state.config?.hotkeys?.screenshot as string | undefined;

  return (
    <section className="home-section">
      <div className="home-section-head">
        <h2>{t('images.heading')}</h2>
        <button
          type="button"
          className="section-link"
          onClick={() => {
            dispatch({type: 'setSearch', query: ''});
            dispatch({type: 'setView', view: 'images', playlistId: null});
          }}>
          {t('home.seeAll')}
        </button>
      </div>
      {preview.length ? (
        <div className="home-images-grid">
          {preview.map(image => (
            <ImageCard key={image.slug} image={image} draggable actions={actions} />
          ))}
        </div>
      ) : (
        <p className="home-empty">
          {bound ? t('images.captureHint', {hotkey: comboLabel(bound)}) : t('images.captureNoKey')}
          {!bound ? (
            <button
              type="button"
              className="section-link"
              onClick={() => dispatch({type: 'setView', view: 'settings'})}>
              {t('home.settings')}
            </button>
          ) : null}
        </p>
      )}
      <OverlayPortal>{overlays}</OverlayPortal>
    </section>
  );
}
