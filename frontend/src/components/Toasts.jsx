// Toasts (DESIGN-RULES A3.8): a small note at the bottom right for things
// that finish ("Saved", "Backup made"), gone after 5 seconds, with Undo
// where it can. Errors stay until closed.
//
// Call toast.success("Saved") / toast.error("Couldn't save") (toast.js)
// from anywhere; <ToastHost /> in App shows them.
import { X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { currentToasts, subscribeToasts, toast } from '../toast.js';
import { N, labels, t } from '../i18n.js';

const COLOR = { success: 'var(--color-ok)', info: 'var(--color-info)', error: 'var(--color-bad)' };
const WORD = labels({ success: N('Done'), info: N('Note'), error: N('Error') });

export function ToastHost() {
  const [list, setList] = useState(currentToasts());
  useEffect(() => subscribeToasts(setList), []);
  if (list.length === 0) return null;
  // (Inside the list below, `t` is each toast.)
  const closeLabel = t('Close');
  return (
    <div className="toast-stack" aria-live="polite">
      {list.map((t) => (
        <div
          key={t.id}
          role={t.kind === 'error' ? 'alert' : 'status'}
          className="overlay-solid rounded-lg px-3 py-2 flex items-start gap-3 text-sm shadow-lg"
          style={{ borderLeft: `4px solid ${COLOR[t.kind]}` }}
        >
          <span className="sr-only">{WORD[t.kind]}: </span>
          <span className="flex-1 py-1.5">{t.message}</span>
          {t.undo && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                toast.dismiss(t.id);
                t.undo();
              }}
            >
              {t.undoLabel}
            </button>
          )}
          <button
            type="button"
            className="btn"
            aria-label={closeLabel}
            onClick={() => toast.dismiss(t.id)}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
