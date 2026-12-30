import { useEffect, useRef, useState } from 'react';
import { withBase } from './base.js';

// Subscribe to /ws/events with capped exponential backoff (1s → 30s).
// `onMessage` is called for every event frame (not just events whose
// type matches). Pass an `events` array to filter at hook level.
// Pass `enabled: false` to drop the connection — used during /login
// or when forms-auth is required but the user isn't signed in.
//
// Returns { connected, lastEvent } so callers can render a "live"
// indicator without needing to track frames themselves.

const BASE_BACKOFF_MS = 1000;
const MAX_BACKOFF_MS = 30_000;

export function useEvents(onMessage, { events: filterTo, enabled = true } = {}) {
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState(null);
  const handlerRef = useRef(onMessage);
  // Kept current after each render (not during it); frames read it when
  // they arrive.
  useEffect(() => {
    handlerRef.current = onMessage;
  });

  useEffect(() => {
    if (!enabled) {
      setConnected(false);
      return;
    }
    let ws;
    let backoff = BASE_BACKOFF_MS;
    let cancelled = false;
    let reconnectTimer;

    function connect() {
      if (cancelled) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const url = `${proto}//${window.location.host}${withBase('/ws/events')}`;
      try {
        ws = new WebSocket(url);
      } catch {
        scheduleReconnect();
        return;
      }

      ws.addEventListener('open', () => {
        backoff = BASE_BACKOFF_MS;
        setConnected(true);
      });

      ws.addEventListener('message', (e) => {
        let frame;
        try {
          frame = JSON.parse(e.data);
        } catch {
          return;
        }
        if (filterTo && !filterTo.includes(frame.event)) return;
        setLastEvent(frame);
        if (handlerRef.current) handlerRef.current(frame);
      });

      ws.addEventListener('close', () => {
        setConnected(false);
        scheduleReconnect();
      });

      ws.addEventListener('error', () => {
        // close handler will run; nothing to do here.
      });
    }

    function scheduleReconnect() {
      if (cancelled) return;
      reconnectTimer = setTimeout(() => {
        backoff = Math.min(backoff * 2, MAX_BACKOFF_MS);
        connect();
      }, backoff);
    }

    connect();

    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer);
      if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    };
  // filterTo is intentionally compared by reference — pass a stable
  // array if you don't want reconnects on every render.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);

  return { connected, lastEvent };
}
