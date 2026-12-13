import {api} from './api';
import {copyToClipboard} from './clipboard';
import type {Clip} from './types';
import type {StatusEvent} from '../state/store';
import {t} from './i18n';

/**
 * Copy a clip's share link, saying plainly when the link only works on this
 * network. A LAN address looks identical to a real share link right up until
 * a friend cannot open it (#105).
 *
 * `onManualCopy` is the fallback for windows with no working clipboard: the
 * link has to be put somewhere the user can select it by hand.
 */
export async function copyShareLink(
  clip: Clip,
  notify: (event: Omit<StatusEvent, 'id'>) => void,
  onManualCopy: (url: string) => void,
): Promise<void> {
  if (!clip.share_url) {
    notify({
      kind: 'error',
      title: t('card.noShareLinkYet'),
      tone: 'error',
      holdMs: 4000,
    });
    return;
  }
  if (!(await copyToClipboard(clip.share_url))) {
    onManualCopy(clip.share_url);
    return;
  }
  if (clip.share_is_public === false) {
    notify({
      kind: 'info',
      title: t('card.linkCopiedLocal'),
      detail: t('card.linkCopiedLocalDetail'),
      tone: 'neutral',
      holdMs: 8000,
    });
  } else {
    notify({kind: 'info', title: t('card.shareLinkCopied'), tone: 'accent', holdMs: 3000});
  }
}

/**
 * The toast detail for a copied clip file. When the window owns the copy and
 * closing the window quits it (Close to tray is off), closing the window
 * clears the clipboard, just as quitting a file manager does, so say so.
 */
export function copiedFileDetail(
  detail: string | undefined,
  copy: {heldByWindow: boolean},
  closeToTray: boolean,
): string | undefined {
  if (!copy.heldByWindow || closeToTray) return detail;
  const note = t('card.copyClearedOnClose');
  return detail ? `${detail} ${note}` : note;
}

/**
 * What the Share button does. By default it copies the link; with
 * `sharing.share_discord_file` it copies a Discord-sized copy of the clip,
 * which can take a while the first time because it has to be encoded.
 */
export async function shareClip(
  clip: Clip,
  discordFile: boolean,
  notify: (event: Omit<StatusEvent, 'id'>) => void,
  onManualCopy: (url: string) => void,
  closeToTray = false,
): Promise<void> {
  if (!discordFile) {
    await copyShareLink(clip, notify, onManualCopy);
    return;
  }
  notify({kind: 'info', title: t('card.discordPreparing'), tone: 'neutral', holdMs: 2500});
  try {
    const copy = await api.copyClipFile(clip.slug, {discord: true});
    const detail = copiedFileDetail(t('card.discordCopiedDetail'), copy, closeToTray);
    notify({
      kind: 'info',
      title: t('card.discordCopied'),
      detail,
      tone: 'accent',
      holdMs: detail === t('card.discordCopiedDetail') ? 4000 : 7000,
    });
  } catch (err) {
    notify({
      kind: 'error',
      title: t('card.errDiscordCopy'),
      detail: (err as Error).message,
      tone: 'error',
      holdMs: 7000,
    });
  }
}

/** The Share button's tooltip, which also has to say that right-click exists. */
export function shareButtonLabel(discordFile: boolean): string {
  return t('card.shareTitle', {action: discordFile ? t('card.copyForDiscord') : t('card.copyShareLink')});
}
