import {t} from './i18n';
import type {PlatformInfo} from './types';

/**
 * How to get read access to the keyboard on this system. A logout is not
 * enough where the user's systemd manager outlives the session, and on Fedora
 * Atomic usermod cannot add anyone to input until the group is in /etc/group.
 */
export function inputGroupFix(platform: PlatformInfo | null | undefined): string {
  if (platform?.os_id === 'bazzite') return t('settings.inputGroupFixBazzite');
  if (platform?.fedora_atomic) return t('settings.inputGroupFixFedoraAtomic');
  return t('settings.inputGroupFix');
}
