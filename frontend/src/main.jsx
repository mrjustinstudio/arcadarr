import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import App from './App.jsx';
import { installLanguageHeader, setLanguage, startingLanguage } from './i18n.js';
import { coverFallback, installFetchBase, urlBase, withBase } from './base.js';
import { applyFont } from './fonts.js';
import { applyColorMode, watchSystemColorMode } from './colorMode.js';
import { applyTheme } from './theme.js';
// Fonts ship with Arcadarr: nothing loads from Google or any other site.
// The themes' own fonts…
import '@fontsource/orbitron/400.css';
import '@fontsource/orbitron/500.css';
import '@fontsource/orbitron/600.css';
import '@fontsource/orbitron/700.css';
import '@fontsource/orbitron/800.css';
import '@fontsource/orbitron/900.css';
import '@fontsource/rajdhani/300.css';
import '@fontsource/rajdhani/400.css';
import '@fontsource/rajdhani/500.css';
import '@fontsource/rajdhani/600.css';
import '@fontsource/rajdhani/700.css';
import '@fontsource/share-tech-mono/400.css';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import '@fontsource/ibm-plex-mono/600.css';
import '@fontsource/press-start-2p/400.css';
// …and the reading fonts (Settings → Appearance).
import '@fontsource/atkinson-hyperlegible/400.css';
import '@fontsource/atkinson-hyperlegible/700.css';
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/ibm-plex-sans/700.css';
import '@fontsource/lexend/400.css';
import '@fontsource/lexend/500.css';
import '@fontsource/lexend/600.css';
import '@fontsource/lexend/700.css';
import './index.css';
import './themes/arcade.css';
import './themes/cartridge.css';
import './themes/ghost.css';
import './themes/playstation.css';
import './themes/atari.css';
import './themes/vapor.css';
import './themes/modes.css';
import './fonts.css';

installFetchBase();
coverFallback();
installLanguageHeader();
applyFont();
applyTheme();
applyColorMode();
watchSystemColorMode();

// The words load before the first page is drawn, so it never flashes in
// English first.
setLanguage(startingLanguage(), { remember: false }).finally(() => {
  ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode>
      <BrowserRouter basename={urlBase() || undefined}>
        <App />
      </BrowserRouter>
    </React.StrictMode>
  );
});

// Register the PWA service worker. Production builds only — Vite's
// dev server doesn't serve a hashed asset graph the SW expects.
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(withBase('/sw.js'), { scope: withBase('/') }).catch(() => {
      // Silent: failure to register the SW is never user-facing.
    });
  });
}
