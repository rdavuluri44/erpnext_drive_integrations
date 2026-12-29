'use client';
import { useEffect } from 'react';
import { useAuthStore } from '@/stores/auth-store';
import { install } from '@/lib/cloud-mail-client';
/** P182: a mail with files that was on its way when the webmail was closed is finished, or is a draft again (lib/cloud-mail-client.ts). */
export function CloudMailFiles() {
  if (typeof window !== 'undefined') install();
  const client = useAuthStore((state) => state.client);
  useEffect(() => {
    const work = client as { cloudGoOn?: () => Promise<void> } | null;
    if (!work?.cloudGoOn) return;
    const look = () => { work.cloudGoOn?.().catch(() => undefined); };
    const soon = setTimeout(look, 20000), often = setInterval(look, 10 * 60000);
    return () => { clearTimeout(soon); clearInterval(often); };
  }, [client]);
  return null;
}
