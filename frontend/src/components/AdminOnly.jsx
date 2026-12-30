import { ShieldAlert } from 'lucide-react';
import { useIsAdmin } from '../useAuth.js';
import { t } from '../i18n.js';

// An admin page opened by someone whose role is User (DESIGN-RULES A8). The
// server refuses its data anyway; this says why instead of showing errors.
export default function AdminOnly({ children, what = t('this page') }) {
  if (useIsAdmin()) return children;
  return (
    <div className="surface rounded-lg p-6 max-w-lg" role="status">
      <div className="flex items-center gap-2 font-body font-semibold">
        <ShieldAlert size={20} aria-hidden="true" /> {t('Only admins can open {what}.', { what })}
      </div>
      <p className="text-sm mt-2" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Ask an admin if you need something changed here.')}
      </p>
    </div>
  );
}
