// After Restart in the account menu (components/AccountMenu.jsx).
const POLL_MS = 2000;
const SLOW_MS = 3 * 60 * 1000;

// After Restart: wait until the app answers again as a new process, then
// reload. Plain fetch, so the "can't reach" banner stays out of the way.
export async function waitForRestart({ onSlow, reload = () => window.location.reload(), sleep } = {}) {
  const pause = sleep ?? ((ms) => new Promise((r) => setTimeout(r, ms)));
  const started = Date.now();
  let slow = false;
  for (;;) {
    await pause(POLL_MS);
    try {
      const r = await fetch('/api/system/lifecycle', { credentials: 'include', cache: 'no-store' });
      // 401: it's back and wants a fresh sign-in; the reload shows it.
      if (r.status === 401) return reload();
      if (r.ok) {
        const d = await r.json();
        if (!d.stopping) return reload();
      }
    } catch {
      /* still down */
    }
    if (!slow && Date.now() - started > SLOW_MS) {
      slow = true;
      onSlow?.();
    }
  }
}
