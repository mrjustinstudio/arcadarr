// The confirm dialog that replaces the browser's confirm / alert / prompt
// (DESIGN-RULES A4). A title naming the action, one sentence of what
// happens, then Cancel and a button named for the action (red when it
// can't be undone). Esc and Cancel close; focus stays inside.
//
//   if (!(await confirmDialog({ title: 'Delete this backup?',
//       body: "It can't be undone.", confirmLabel: 'Delete' }))) return;
//
//   const id = await chooseDialog({ title: 'Add to which collection?',
//       options: [{ value: 1, label: 'Favourites' }], confirmLabel: 'Add' });
//
// The functions are in confirm.js; <ConfirmHost /> in App shows them.
import { useEffect, useRef, useState } from 'react';

import { closeDialog, currentDialog, subscribeDialog } from '../confirm.js';

const FOCUSABLE = 'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])';

export function ConfirmHost() {
  const [req, setReq] = useState(currentDialog());
  useEffect(() => subscribeDialog(setReq), []);
  if (!req) return null;
  return <Dialog key={req.id} req={req} />;
}

function Dialog({ req }) {
  const [choice, setChoice] = useState(
    req.kind === 'choose' && req.options?.length ? String(req.options[0].value) : '',
  );
  const box = useRef(null);
  const cancelValue = req.kind === 'choose' ? null : false;

  useEffect(() => {
    const before = document.activeElement;
    // Start on the safe button (Cancel) for a dangerous action.
    const first = box.current?.querySelector(req.danger ? '[data-cancel]' : 'select, [data-confirm]');
    first?.focus();
    return () => before?.focus?.();
  }, [req]);

  function onKeyDown(e) {
    if (e.key === 'Escape') {
      e.stopPropagation();
      closeDialog(cancelValue);
      return;
    }
    if (e.key !== 'Tab') return;
    const nodes = [...box.current.querySelectorAll(FOCUSABLE)];
    if (nodes.length === 0) return;
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function confirm() {
    if (req.kind === 'choose') {
      const opt = req.options.find((o) => String(o.value) === choice);
      closeDialog(opt ? opt.value : null);
    } else {
      closeDialog(true);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center p-4"
      style={{ background: 'rgba(0, 0, 0, 0.55)', backdropFilter: 'blur(3px)' }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) closeDialog(cancelValue);
      }}
    >
      <div
        ref={box}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby={req.body ? 'confirm-body' : undefined}
        onKeyDown={onKeyDown}
        className="overlay-solid rounded-lg p-5 w-full max-w-md shadow-xl"
      >
        <h2 id="confirm-title" className="font-display text-lg mb-2">{req.title}</h2>
        {req.body && (
          <p id="confirm-body" className="text-sm mb-4" style={{ color: 'var(--color-ink-dim)' }}>
            {req.body}
          </p>
        )}
        {req.kind === 'choose' && (
          <select
            aria-label={req.title}
            value={choice}
            onChange={(e) => setChoice(e.target.value)}
            className="w-full mb-4 px-3 rounded-md surface-2 text-sm"
            style={{ minHeight: 36 }}
          >
            {req.options.map((o) => (
              <option key={o.value} value={String(o.value)}>{o.label}</option>
            ))}
          </select>
        )}
        <div className="flex justify-end gap-2 flex-wrap">
          {req.kind !== 'notice' && (
            <button type="button" className="btn" data-cancel onClick={() => closeDialog(cancelValue)}>
              {req.cancelLabel}
            </button>
          )}
          <button
            type="button"
            data-confirm
            className={`btn ${req.danger ? 'btn--danger' : 'btn--primary'}`}
            onClick={confirm}
          >
            {req.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
