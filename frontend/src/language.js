// Picking a language (APP-BASELINE.md, item 6): the pages change at once,
// and the choice is kept on the person's account when there is one
// (PUT /api/users/me/language), else on this device. '' follows the
// browser.
import { putJSON } from './api.js';
import { browserLanguage, setLanguage } from './i18n.js';
import { refreshAuth } from './useAuth.js';

export async function chooseLanguage(code) {
  await setLanguage(code || browserLanguage());
  try {
    const saved = await putJSON('/api/users/me/language', { language: code || '' });
    if (saved?.saved) await refreshAuth();
  } catch {
    // The page keeps it on this device anyway.
  }
}
