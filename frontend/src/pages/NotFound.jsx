import { Compass } from 'lucide-react';
import { Link, useLocation } from 'react-router';
import { t } from '../i18n.js';

// An address the app has no page for (DESIGN-RULES: never a blank page).
export default function NotFound() {
  const { pathname } = useLocation();
  return (
    <div className="surface rounded-lg p-6 max-w-lg" role="status">
      <h1 className="font-body font-semibold text-lg flex items-center gap-2">
        <Compass size={20} aria-hidden="true" /> {t('There’s no page here')}
      </h1>
      <p className="text-sm mt-2" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Arcadarr has no page at {address}. Check the address, or go back to the library.', {
          address: <span className="font-mono">{pathname}</span>,
        })}
      </p>
      <Link to="/games" className="btn btn--primary inline-block mt-4">{t('Open the library')}</Link>
    </div>
  );
}
