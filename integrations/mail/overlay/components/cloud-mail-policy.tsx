'use client';
import { useEffect } from 'react';
// P18 (owner, 29 November 2026): people use mail only in the Desk's webmail and in our phone app, never in another
// mail app. The server refuses app passwords, API keys and the other mail apps' protocols for people
// (integrations/mail/stalwart_bootstrap.py, restrict_people); this hides the settings page that would offer them
// ("Security": app passwords, API keys and the set-up of other mail apps), everywhere, not only inside the Desk.
export function CloudMailPolicy() {
  useEffect(() => {
    const css = document.createElement('style'); css.id = 'cloud-mail-policy';
    css.textContent = '[data-testid="settings-tab-security"]{display:none!important}';
    document.head.appendChild(css);
    return () => { css.remove(); };
  }, []);
  return null;
}
