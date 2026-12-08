// The backend stores and returns times as server local time
// ("YYYY-MM-DD HH:MM:SS"). Show them exactly as received: never parse them
// with Date, which would convert them to the browser's time zone.

export function formatServerDateTime(value, { seconds = false } = {}) {
  if (!value) return ''
  const text = String(value).replace('T', ' ')
  return seconds ? text.slice(0, 19) : text.slice(0, 16)
}

export function serverDateKey(value) {
  return value ? String(value).slice(0, 10) : ''
}
