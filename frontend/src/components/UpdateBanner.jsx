import { useState } from 'react';
import { Link } from 'react-router';
import { useFetch } from '../useFetch.js';
import { isAdmin, useAuthStatus } from '../useAuth.js';
import { t } from '../i18n.js';

const DISMISSED_KEY = 'arcadarr-update-dismissed';

// "Arcadarr X is out. What's new · Hide": from the daily release check
// (services/update_check.py). What's new opens System > Updates. Hidden
// per version once dismissed, and when the check is off in Settings > About.
export default function UpdateBanner({ data: given } = {}) {
  // The release check is an admin's: a User's page doesn't ask (it would only
  // get a 403), and nobody asks before the sign-in answer is in. App passes
  // the answer in (it asks before drawing the page); alone, it asks itself.
  const auth = useAuthStatus();
  const alone = given === undefined;
  const { data: fetched } = useFetch(alone && !auth.loading && isAdmin(auth) ? '/api/system/update' : null);
  const data = alone ? fetched : given;
  const [dismissed, setDismissed] = useState(() => {
    try {
      return localStorage.getItem(DISMISSED_KEY);
    } catch {
      return null;
    }
  });
  if (!data?.update_available || dismissed === data.latest) return null;
  const version = String(data.latest).replace(/^v/, '');

  function dismiss() {
    try {
      localStorage.setItem(DISMISSED_KEY, data.latest);
    } catch {
      /* private mode: hide for this page only */
    }
    setDismissed(data.latest);
  }

  return (
    <div
      role="status"
      className="px-4 py-2 flex items-center justify-between gap-3 text-sm border-b divider flex-wrap"
      style={{ background: 'var(--color-surface-2)', color: 'var(--color-ink)', borderLeft: '4px solid var(--color-accent)' }}
    >
      <span>
        <strong>{t('Arcadarr {version} is out.', { version })}</strong>{' '}
        <span style={{ color: 'var(--color-ink-dim)' }}>{t('You have {version}.', { version: data.current })}</span>
      </span>
      <div className="flex items-center gap-2">
        <Link to="/system?tab=Updates" className="btn btn--primary">
          {t("What's new")}
        </Link>
        <button
          type="button"
          onClick={dismiss}
          className="btn"
          aria-label={t('Hide the notice about Arcadarr {version}', { version })}
        >
          {t('Hide')}
        </button>
      </div>
    </div>
  );
}
