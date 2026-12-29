const FINISH = 'https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
const SIGNED_OUT = 'https://erp.example.com/login?logged_out=1';
/** P53: the Desk (portal page) that frames this app and holds the one sign-out. */
export const DESK = 'https://erp.example.com';
let remoteCleanup = false;
export function logoutEpoch(): string {
  return typeof document === 'undefined' ? '' : document.cookie.split(';').find(v => v.trim().startsWith('cloud_logout_epoch='))?.trim() || '';
}
/** Nobody clicked here: no form of this page may hold the sign-out up with the browser's own "Leave site?" box, which can stand unseen. */
export function markRemoteCleanup(): void {
  remoteCleanup = true;
  window.addEventListener('beforeunload', e => e.stopImmediatePropagation(), true);
}
/** Saves the messages being written here (email-composer.tsx listens) before this page goes; not waited for longer than `ms`. */
export function keepDrafts(ms = 1400): Promise<void> {
  const jobs: Promise<unknown>[] = [];
  window.dispatchEvent(new CustomEvent('cloud:keep', { detail: jobs }));
  return Promise.race([Promise.allSettled(jobs).then(() => undefined), new Promise<void>(done => setTimeout(done, ms))]);
}
/** Whose mail stands here, for the Desk, which compares it with its own person: the login the mail server confirmed, never the address of
    a sender identity (an alias). '' (not compared) for an account somebody added beside the sign-in's own, and when that is not known. */
export function accountForDesk(client: { getSessionUsername?: () => string | undefined } | null | undefined, account: { providerSession?: boolean } | null | undefined, accounts: number): string {
  if (!client || !(account?.providerSession ?? accounts <= 1)) return '';
  try { return client.getSessionUsername?.() || ''; } catch { return ''; }
}
export function finishWorkspaceLogout(userInitiated: boolean): boolean {
  if (typeof window === 'undefined') return false;
  if (remoteCleanup || !userInitiated) {
    if (remoteCleanup) window.location.replace(SIGNED_OUT);
    return remoteCleanup;
  }
  const epoch = crypto.randomUUID();
  document.cookie = `cloud_logout_epoch=${epoch}; Domain=example.com; Path=/; Secure; SameSite=Lax; Max-Age=604800`;
  if (window.self !== window.top) {
    window.parent.postMessage({ source: 'cloud-session', type: 'logout' }, 'https://erp.example.com');
  } else window.location.replace(FINISH);
  return true;
}
