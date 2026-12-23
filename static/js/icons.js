// Inline SVG icon set (no external assets) + brand mark.

const PATHS = {
  home: '<path d="M3 10.8 12 3.5l9 7.3"/><path d="M5.5 9.5V20.5h13V9.5"/><path d="M9.8 20.5v-5.8h4.4v5.8"/>',
  core: '<rect x="4" y="4" width="7" height="7" rx="1.8"/><rect x="13" y="4" width="7" height="7" rx="1.8"/><rect x="8.5" y="13" width="7" height="7" rx="1.8"/>',
  alphabet: '<path d="M4 19l4.8-14h1.4L15 19M5.9 14.2h7M17 19V5h3.1a2.9 2.9 0 0 1 0 5.8H17M20.1 10.8a3.2 3.2 0 0 1 0 6.4H17"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/>',
  moon: '<path d="M20.5 14.2A8.2 8.2 0 1 1 9.8 3.5a6.6 6.6 0 0 0 10.7 10.7z"/>',
  lessons:
    '<path d="M9 4 3 6.2v13.6L9 17.6l6 2.2 6-2.2V4l-6 2.2L9 4z"/><path d="M9 4v13.6M15 6.2v13.6"/>',
  phrasebook:
    '<path d="M2.5 5.5c3-1 6.3-.8 9.5.8 3.2-1.6 6.5-1.8 9.5-.8v13.2c-3-1-6.3-.8-9.5.8-3.2-1.6-6.5-1.8-9.5-.8V5.5z"/><path d="M12 6.3v13.2"/>',
  tutor:
    '<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5c-1.4 0-2.8-.3-4-1L3.5 21l1.6-4.4A8.5 8.5 0 1 1 21 11.5z"/><path d="M12 8.2l1 2.1 2.3.3-1.7 1.6.4 2.3-2-1.1-2 1.1.4-2.3-1.7-1.6 2.3-.3z" fill="currentColor" stroke="none"/>',
  progress: '<path d="M3.5 20.5h17"/><path d="M7 20.5v-6.2M12 20.5V4.5M17 20.5v-9.5"/>',
  settings:
    '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  play: '<path d="M8 5.2v13.6L19 12z" fill="currentColor" stroke="none"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" stroke="none"/>',
  volume:
    '<path d="M11 5 6.2 9H3v6h3.2L11 19V5z"/><path d="M15.6 8.6a4.8 4.8 0 0 1 0 6.8"/><path d="M18.6 5.6a9 9 0 0 1 0 12.8"/>',
  slow: '<circle cx="12" cy="12" r="8.5"/><path d="M10 9v6l5-3z" fill="currentColor" stroke="none"/>',
  mic: '<rect x="9" y="2.5" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0"/><path d="M12 17.5v4M8.5 21.5h7"/>',
  star: '<path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M9.5 7V4.2h5V7M6.5 7l1 13.2h9L18 7M10 11v5.5M14 11v5.5"/>',
  check: '<path d="M5 12.6l4.4 4.4L19 6.8"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  arrowLeft: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  chevronRight: '<path d="M9 6l6 6-6 6"/>',
  clock: '<circle cx="12" cy="12" r="8.6"/><path d="M12 7.2v5l3.2 1.9"/>',
  flame:
    '<path d="M12 2.8c.9 3.1 4.6 5.2 4.6 9.5a4.6 4.6 0 0 1-9.2 0c0-1.7.7-3.1 1.8-4.4.2 1.4.9 2.4 1.9 2.9 0-2.9.4-5.5.9-8z"/><path d="M12 21.2a2.6 2.6 0 0 1-2.6-2.6c0-1.2.7-2 1.5-2.8.3 1 1.1 1.5 1.1 3.4"/>',
  lock: '<rect x="5.5" y="10.5" width="13" height="9.5" rx="2.5"/><path d="M8.2 10.5V7.8a3.8 3.8 0 0 1 7.6 0v2.7"/>',
  refresh: '<path d="M20 11.2A8.2 8.2 0 0 0 5 7M4.5 3.8V7.4H8"/><path d="M4 12.8A8.2 8.2 0 0 0 19 17M19.5 20.2v-3.6H16"/>',
  send: '<path d="M21 3 10.2 13.8"/><path d="M21 3l-6.5 18-4.3-7.2L3 9.5z"/>',
  sparkles:
    '<path d="M11 3.5l1.9 4.4 4.4 1.9-4.4 1.9L11 16.1l-1.9-4.4-4.4-1.9 4.4-1.9z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"/>',
  download: '<path d="M12 3.5v11.8M7.2 10.8 12 15.6l4.8-4.8M4 20.5h16"/>',
  trophy:
    '<path d="M7.5 4h9v4.8a4.5 4.5 0 0 1-9 0V4z"/><path d="M7.5 5.8H4.2v1.4a3.2 3.2 0 0 0 3.3 3.2M16.5 5.8h3.3v1.4a3.2 3.2 0 0 1-3.3 3.2"/><path d="M12 13.3v3.9M8.5 20.5h7M10 17.2h4v3.3h-4z"/>',
  edit: '<path d="M4 20l.8-4.2L16.6 4a2 2 0 0 1 2.8 0l.6.6a2 2 0 0 1 0 2.8L8.2 19.2z"/><path d="M14.5 6.2l3.3 3.3"/>',
  bolt: '<path d="M13 2.5 5.8 13.4h4.7L10.9 21.5l7.4-11h-4.7z"/>',
  list: '<path d="M8 6.5h12M8 12h12M8 17.5h12"/><circle cx="4.2" cy="6.5" r="1.1" fill="currentColor" stroke="none"/><circle cx="4.2" cy="12" r="1.1" fill="currentColor" stroke="none"/><circle cx="4.2" cy="17.5" r="1.1" fill="currentColor" stroke="none"/>',
  offline:
    '<path d="M3 3l18 18"/><path d="M8.5 16.5a5 5 0 0 1 6.4-.5"/><path d="M5 12.8a10 10 0 0 1 3.2-2.1M19 12.8a10 10 0 0 0-3.6-2.3M2 9.2a14.5 14.5 0 0 1 4.3-2.7M22 9.2a14.5 14.5 0 0 0-8.7-3.1"/><circle cx="12" cy="19.5" r="1" fill="currentColor" stroke="none"/>',
  search: '<circle cx="11" cy="11" r="6.8"/><path d="M20 20l-4.2-4.2"/>',
  eye: '<path d="M2.5 12s3.5-6.2 9.5-6.2S21.5 12 21.5 12s-3.5 6.2-9.5 6.2S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.6"/>',
  translate:
    '<path d="M4 5.5h9M8.5 3.5v2M11 5.5c-.8 3.6-3.2 6.4-6.5 8.2"/><path d="M5 9.5c1.5 1.9 3.3 3.4 5.5 4.3"/><path d="M13 20l3.6-9 3.6 9M14.3 17.2h4.6"/>',
  eyeOff: '<path d="M3 3l18 18"/><path d="M10.6 6.1A9.6 9.6 0 0 1 12 5.8c6 0 9.5 6.2 9.5 6.2a16 16 0 0 1-2.7 3.5M6.3 7.4A16 16 0 0 0 2.5 12s3.5 6.2 9.5 6.2a9.3 9.3 0 0 0 3.4-.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
};

export function icon(name, size = 20, extraClass = '') {
  const body = PATHS[name] || '';
  return `<svg class="icon ${extraClass}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

export function brandMark(size = 30) {
  return `<svg class="brand-mark" width="${size}" height="${size}" viewBox="0 0 48 48" aria-hidden="true" focusable="false"><rect width="48" height="48" rx="13" fill="#6544c2"/><rect x="20" y="6" width="8" height="6" rx="2.5" fill="#f6bd86"/><rect x="17" y="10.5" width="14" height="5" rx="2.5" fill="#fff7ec"/><rect x="21" y="14" width="6" height="10" rx="2.5" fill="#fff7ec"/><circle cx="24" cy="30" r="10" fill="#fff7ec"/><path d="M15.2 31.5a10 10 0 0 0 17.6 0z" fill="#f39a52"/><circle cx="21" cy="34.5" r="1.6" fill="#ffe9d2"/><circle cx="26.8" cy="36" r="1.2" fill="#ffe9d2"/><circle cx="27" cy="32.4" r=".8" fill="#ffe9d2"/><circle cx="24" cy="18" r="1.4" fill="#f6bd86"/></svg>`;
}
