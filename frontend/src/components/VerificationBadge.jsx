import { BadgeCheck } from 'lucide-react';
import { N, t } from '../i18n.js';

// No-Intro and Redump are names; the other two are words, shown with t().
const TONE = {
  verified_nointro: { label: 'No-Intro', verified: true, color: 'var(--color-ok)' },
  verified_redump:  { label: 'Redump', verified: true,  color: 'var(--color-ok)' },
  unverified:       { label: N('Unverified'), color: 'var(--color-ink-dim)' },
  bad_dump:         { label: N('Bad dump'),  color: 'var(--color-bad)' },
};

export default function VerificationBadge({ status }) {
  const tone = TONE[status] ?? TONE.unverified;
  return (
    <span
      className="inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
      style={{ color: tone.color, border: `1px solid color-mix(in srgb, ${tone.color} 33%, transparent)`, background: `color-mix(in srgb, ${tone.color} 6%, transparent)` }}
    >
      {tone.verified && <BadgeCheck size={12} className="inline mr-1 -mt-0.5" aria-hidden="true" />}
      {tone.verified ? tone.label : t(tone.label)}
      {tone.verified && <span className="sr-only"> {t('verified')}</span>}
    </span>
  );
}
