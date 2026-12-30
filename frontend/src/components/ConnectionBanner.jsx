// "Can't reach Arcadarr. Retrying…" across the top when the app's own
// server doesn't answer (DESIGN-RULES A3.5). Pages keep what they last
// showed; see connection.js.
import { useEffect, useState } from 'react';

import { isOffline, probe, subscribe } from '../connection.js';
import { t } from '../i18n.js';

export default function ConnectionBanner() {
  const [offline, setOffline] = useState(isOffline());
  useEffect(() => subscribe(setOffline), []);
  if (!offline) return null;
  return (
    <div
      role="alert"
      className="px-4 py-2 flex items-center justify-between gap-3 text-sm border-b divider flex-wrap"
      style={{ background: 'var(--color-surface-2)', borderLeft: '4px solid var(--color-bad)' }}
    >
      <span>
        <strong>{t("Can't reach Arcadarr.")}</strong>{' '}
        <span style={{ color: 'var(--color-ink-dim)' }}>
          {t('Retrying… What you see is from before the connection dropped.')}
        </span>
      </span>
      <button type="button" className="btn" onClick={() => probe()}>
        {t('Try now')}
      </button>
    </div>
  );
}
