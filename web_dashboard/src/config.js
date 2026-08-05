// Central backend host resolution.
//
// When the dashboard is opened on the host machine it is served from
// localhost, but when it is *cast* to another device (TV / phone / tablet)
// it is served from the host machine's LAN IP. Hardcoding "localhost" broke
// every API/WebSocket call in that case (on a TV, "localhost" is the TV).
//
// Deriving the host from window.location means the dashboard talks to whatever
// machine served it — works identically on the host and on a cast device.
export const API_HOST =
  (typeof window !== 'undefined' && window.location && window.location.hostname)
    ? window.location.hostname
    : 'localhost';

export const API_PORT = 5000;
export const API_BASE = `http://${API_HOST}:${API_PORT}`;
export const WS_BASE = `ws://${API_HOST}:${API_PORT}`;

// True when this dashboard instance is a cast display (opened via ?cast=<id>).
export function getCastSession() {
  try {
    return new URLSearchParams(window.location.search).get('cast');
  } catch {
    return null;
  }
}
