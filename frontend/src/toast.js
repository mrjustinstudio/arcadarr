// Toasts' store. See components/Toasts.jsx.
import { t } from './i18n.js';

export const TOAST_MS = 5000;

let nextId = 1;
let items = [];
const listeners = new Set();

export function subscribeToasts(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function currentToasts() {
  return items;
}

function emit() {
  listeners.forEach((fn) => fn(items));
}

function dismiss(id) {
  items = items.filter((t) => t.id !== id);
  emit();
}

function add(kind, message, { undo, undoLabel = t('Undo') } = {}) {
  const id = nextId++;
  items = [...items, { id, kind, message, undo, undoLabel }];
  emit();
  if (kind !== 'error') setTimeout(() => dismiss(id), TOAST_MS);
  return id;
}

export const toast = {
  success: (message, opts) => add('success', message, opts),
  info: (message, opts) => add('info', message, opts),
  error: (message, opts) => add('error', message, opts),
  dismiss,
  // Tests only.
  _clear: () => {
    items = [];
    emit();
  },
};

