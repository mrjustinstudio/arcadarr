const TONE = {
  verified_nointro: { label: 'No-Intro ✓', color: '#22c55e' },
  verified_redump:  { label: 'Redump ✓',  color: '#22c55e' },
  unverified:       { label: 'Unverified', color: '#a8a8c8' },
  bad_dump:         { label: 'Bad dump',  color: '#ef4444' },
};

export default function VerificationBadge({ status }) {
  const t = TONE[status] ?? TONE.unverified;
  return (
    <span
      className="inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
      style={{ color: t.color, border: `1px solid ${t.color}55`, background: `${t.color}10` }}
    >
      {t.label}
    </span>
  );
}
