// Static display metadata for the five languages (labels, colours, TTS tags).
// All progress/data always comes from the server API.

export const LANGUAGES = [
  {
    code: 'it',
    name: 'Italian',
    native: 'Italiano',
    tts: 'it-IT',
    short: 'IT',
    level: 'A1 → conversational B1',
    sample: 'Ciao! Come stai oggi?',
  },
  {
    code: 'fi',
    name: 'Finnish',
    native: 'Suomi',
    tts: 'fi-FI',
    short: 'FI',
    level: 'A1 → everyday fluency',
    sample: 'Hei! Mitä kuuluu?',
  },
  {
    code: 'ru',
    name: 'Russian',
    native: 'Русский',
    tts: 'ru-RU',
    short: 'RU',
    level: 'A0 → speaking & listening',
    sample: 'Привет! Как дела?',
  },
  {
    code: 'uk',
    name: 'Ukrainian',
    native: 'Українська',
    tts: 'uk-UA',
    short: 'UK',
    level: 'A0 → speaking & listening',
    sample: 'Привіт! Як справи?',
  },
  {
    code: 'zh',
    name: 'Chinese',
    native: '中文',
    tts: 'zh-CN',
    short: 'ZH',
    level: 'A0 → speaking & listening',
    sample: '你好！你好吗？',
  },
];

const BY_CODE = Object.fromEntries(LANGUAGES.map((l) => [l.code, l]));

export function lang(code) {
  return (
    BY_CODE[code] || {
      code: code || '',
      name: code ? code.toUpperCase() : 'Language',
      native: '',
      tts: '',
      short: (code || '?').toUpperCase(),
      level: '',
      sample: '',
    }
  );
}

export function langClass(code) {
  return BY_CODE[code] ? `lang-${code}` : '';
}

export function ttsLang(code) {
  return (BY_CODE[code] && BY_CODE[code].tts) || '';
}

export const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
export const DAY_LABELS = {
  mon: 'Monday',
  tue: 'Tuesday',
  wed: 'Wednesday',
  thu: 'Thursday',
  fri: 'Friday',
  sat: 'Saturday',
  sun: 'Sunday',
};
export const DAY_SHORT = { mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun' };

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// dd/mm/yyyy from an ISO date or timestamp string.
export function formatDate(value) {
  if (!value) return '';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  if (m) return `${m[3]}/${m[2]}/${m[1]}`;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  return `${dd}/${mm}/${d.getFullYear()}`;
}

// Short "18 Dec" from YYYY-MM-DD.
export function formatDayMonth(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''));
  if (!m) return '';
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1] || ''}`;
}

export function situationLabel(slug) {
  if (!slug) return 'General';
  return String(slug)
    .replace(/[-_]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
