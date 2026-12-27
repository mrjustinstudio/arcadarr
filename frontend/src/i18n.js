// Tiny i18n scaffold. We default to English; new languages drop in as
// additional dictionaries here. Strings live by key so future
// extraction tooling can find them. Use `t('nav.dashboard')` rather
// than passing literal English to the helper.
//
// This is intentionally pre-React-Intl — adding a real i18n library
// can come when we have a second locale to test against.

const en = {
  'nav.dashboard': 'Dashboard',
  'nav.games': 'Games',
  'nav.wanted': 'Wanted',
  'nav.discover': 'Discover',
  'nav.calendar': 'Calendar',
  'nav.history': 'History',
  'nav.activity': 'Activity',
  'nav.import': 'Import',
  'nav.platforms': 'Platforms',
  'nav.settings': 'Settings',
  'nav.more': 'More',

  'common.refresh': 'Refresh',
  'common.save': 'Save',
  'common.cancel': 'Cancel',
  'common.delete': 'Delete',
  'common.add': 'Add',
  'common.dismiss': 'Dismiss',
  'common.loading': 'Loading…',
  'common.empty': 'Nothing here yet',
  'common.test_connection': 'Test connection',
  'common.sign_in': 'Sign in',
  'common.sign_out': 'Sign out',
  'common.set_password': 'Set password',

  'auth.password': 'Password',
  'auth.password_placeholder_min8': 'at least 8 characters',
  'auth.forgot_hint': 'Forgot? Run',
};

const dictionaries = { en };

let _locale = 'en';

export function setLocale(loc) {
  if (dictionaries[loc]) _locale = loc;
}

export function t(key, fallback) {
  const dict = dictionaries[_locale] || dictionaries.en;
  return dict[key] ?? fallback ?? key;
}

export const SUPPORTED_LOCALES = Object.keys(dictionaries);
