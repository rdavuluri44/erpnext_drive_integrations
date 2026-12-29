/**
 * P182: here nothing moves to a window of its own. Mail runs inside the Desk, and only the Desk can ask the business system for the
 * files of a mail (lib/cloud-mail-client.ts). A window of its own has no Desk around it. Upstream offers it in an installed app and,
 * for a composer, in every browser tab on a computer.
 */

import '@/lib/desktop/types';

export function hasDesktopWindows(): boolean {
  return typeof window !== 'undefined' && !!window.bulwarkDesktop?.windows;
}

export function popoutsAvailable(): boolean {
  return false;
}

export function composerPopoutsAvailable(): boolean {
  return false;
}
