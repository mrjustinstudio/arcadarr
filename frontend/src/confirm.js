// The confirm dialog's store: what is open, and the promise to settle.
// See components/ConfirmDialog.jsx for how it looks and how to call it.
import { t } from './i18n.js';

let current = null;
let nextId = 1;
const listeners = new Set();

function open(request) {
  return new Promise((resolve) => {
    // A second request while one is open: the first counts as cancelled.
    if (current) current.resolve(current.kind === 'choose' ? null : false);
    current = { ...request, id: nextId++, resolve };
    listeners.forEach((fn) => fn(current));
  });
}

export function closeDialog(value) {
  const c = current;
  current = null;
  listeners.forEach((fn) => fn(null));
  c?.resolve(value);
}

export function confirmDialog({ title, body, confirmLabel = t('OK'), danger = true, cancelLabel = t('Cancel') }) {
  return open({ kind: 'confirm', title, body, confirmLabel, danger, cancelLabel });
}

export function chooseDialog({ title, body, options, confirmLabel = t('OK'), cancelLabel = t('Cancel') }) {
  return open({ kind: 'choose', title, body, options, confirmLabel, cancelLabel, danger: false });
}

// A notice with one button (for what used to be alert()).
export function noticeDialog({ title, body, confirmLabel = t('OK') }) {
  return open({ kind: 'notice', title, body, confirmLabel, danger: false });
}

export function currentDialog() {
  return current;
}

export function subscribeDialog(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Tests only.
export function _reset() {
  current = null;
  listeners.clear();
}
