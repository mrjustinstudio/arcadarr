// The toolbar row under the page title (DESIGN-RULES B2.1): actions on the
// left as an icon over a short label, view options on the right in the
// order Options, View, Sort, Filter.
//
//   <PageToolbar actions={<>
//       <ToolbarButton icon={RefreshCw} label="Refresh" onClick={refetch} />
//     </>}>
//     <ToolbarMenu icon={Eye} label="View">
//       <MenuRadio checked={view === 'table'} onSelect={() => setView('table')}>Table</MenuRadio>
//     </ToolbarMenu>
//   </PageToolbar>
import { Check } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { t } from '../i18n.js';

export default function PageToolbar({ actions, children, label = t('Page actions') }) {
  return (
    <div role="toolbar" aria-label={label}
         className="page-toolbar surface rounded-lg px-1.5 py-1 mb-4 flex flex-wrap items-center gap-1">
      <div className="flex flex-wrap items-center gap-1">{actions}</div>
      <div className="flex-1" />
      <div className="flex flex-wrap items-center gap-1">{children}</div>
    </div>
  );
}

// adminOnly: hidden while someone with the User role is signed in.
export function ToolbarButton({ icon: Icon, label, onClick, disabled, active, danger, title, adminOnly, ...rest }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={title}
      aria-pressed={active === undefined ? undefined : Boolean(active)}
      className={`toolbar-button${active ? ' is-active' : ''}${adminOnly ? ' admin-only' : ''}`}
      style={danger ? { color: 'var(--color-bad)' } : undefined}
      {...rest}
    >
      {Icon && <Icon size={18} aria-hidden="true" />}
      <span>{label}</span>
    </button>
  );
}

// A toolbar button that opens a small menu. Esc or a click outside closes
// it and focus goes back to the button.
export function ToolbarMenu({ icon: Icon, label, children, badge }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef(null);
  const button = useRef(null);
  const id = useId();

  useEffect(() => {
    if (!open) return undefined;
    function outside(e) {
      if (!wrap.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener('mousedown', outside);
    wrap.current?.querySelector('[role^="menuitem"]')?.focus();
    return () => document.removeEventListener('mousedown', outside);
  }, [open]);

  function onKeyDown(e) {
    if (e.key === 'Escape' && open) {
      e.stopPropagation();
      setOpen(false);
      button.current?.focus();
      return;
    }
    if (!open || !['ArrowDown', 'ArrowUp'].includes(e.key)) return;
    e.preventDefault();
    const items = [...wrap.current.querySelectorAll('[role^="menuitem"]')];
    const at = items.indexOf(document.activeElement);
    const next = e.key === 'ArrowDown' ? (at + 1) % items.length : (at - 1 + items.length) % items.length;
    items[next]?.focus();
  }

  return (
    <div className="relative" ref={wrap} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className={`toolbar-button${badge ? ' is-active' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((v) => !v)}
      >
        {Icon && <Icon size={18} aria-hidden="true" />}
        <span>{label}{badge ? ` (${badge})` : ''}</span>
      </button>
      {open && (
        <div id={id} role="menu" aria-label={label}
             className="overlay-solid absolute right-0 mt-1 z-40 min-w-[200px] rounded-lg py-1 shadow-xl"
             onClick={(e) => {
               if (e.target.closest('[data-closes]')) {
                 setOpen(false);
                 button.current?.focus();
               }
             }}>
          {children}
        </div>
      )}
    </div>
  );
}

export function MenuHeading({ children }) {
  return (
    <div className="px-3 pt-2 pb-1 text-xs font-semibold" style={{ color: 'var(--color-ink-dim)' }}>
      {children}
    </div>
  );
}

// One choice of several (View, Sort): picking it closes the menu.
export function MenuRadio({ checked, onSelect, children }) {
  return (
    <button type="button" role="menuitemradio" aria-checked={checked} data-closes
            onClick={onSelect} className="menu-item">
      <span className="w-4 shrink-0">{checked && <Check size={14} aria-hidden="true" />}</span>
      {children}
    </button>
  );
}

// An on/off choice (Filter, columns): the menu stays open.
export function MenuCheck({ checked, onToggle, children, disabled }) {
  return (
    <button type="button" role="menuitemcheckbox" aria-checked={checked} disabled={disabled}
            onClick={onToggle} className="menu-item">
      <span className="w-4 shrink-0">{checked && <Check size={14} aria-hidden="true" />}</span>
      {children}
    </button>
  );
}
