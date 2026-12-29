/**
 * Ours (P198, 29 December 2026): the webmail signs in inside its own frame of the Desk. Before, every first opening of
 * Mail took the whole window to the sign-in service and back, and the Desk lost its open tabs and half-written forms.
 *
 * The sign-in service refuses to be shown in a frame, but with a running sign-in it answers with a redirect and shows
 * nothing. `prompt=none` (OpenID Connect Core, 3.1.2.1) makes that certain: without a running sign-in it sends the
 * frame back with an error instead of a page.
 */
type Win = { self: unknown; top: unknown };

export function inFrame(win: Win = window): boolean {
  try { return win.self !== win.top; } catch { return true; }
}

/** The address for the page's own attempt, or null when a page of the sign-in service is asked for on purpose. */
export function silentSignIn(authorizeUrl: string): string | null {
  let url: URL;
  try { url = new URL(authorizeUrl); } catch { return null; }
  if (url.protocol !== 'https:' || url.searchParams.has('prompt')) return null;
  url.searchParams.set('prompt', 'none');
  return url.toString();
}

const NEEDS_PERSON = ['login_required', 'interaction_required', 'consent_required', 'account_selection_required'];

/** The answer to an attempt in a frame says that somebody has to sign in: the sign-in page, not an error. */
export function needsPerson(error: string | null, win?: Win): boolean {
  return !!error && NEEDS_PERSON.includes(error) && inFrame(win);
}
