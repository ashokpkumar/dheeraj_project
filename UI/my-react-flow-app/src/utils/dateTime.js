export function formatLocalDateTime(value, options) {
  if (!value) return ''
  return new Date(value).toLocaleString(undefined, options)
}

export function localDateKey(value) {
  const date = new Date(value)
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, '0'),
    String(date.getDate()).padStart(2, '0'),
  ].join('-')
}
