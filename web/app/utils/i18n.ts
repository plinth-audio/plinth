// Translations. The web interface is written in English; `tr('English text')` looks it up in the catalog of the
// current language (locales/<lang>.json: English → translation). Placeholders: tr('{n} songs', { n: 3 }).
// Texts that come from the stand (setting labels, widget names, errors) are already translated by the stand;
// trName() translates built-in names that are stored as data (layout "Default" …) with the stand's catalog.
// Module-level state is fine here: the interface is a single-page app without server rendering.
import de from '~/locales/de.json'

const BUILT_IN: Record<string, Record<string, string>> = { de }

export const LANGUAGES: Record<string, string> = { en: 'English', de: 'Deutsch' }

export const lang = ref<string>(browserLanguage())
const standCatalog = ref<Record<string, string>>({})

export function browserLanguage(): string {
  const l = (typeof navigator !== 'undefined' ? navigator.language : 'en').toLowerCase()
  return l.startsWith('de') ? 'de' : 'en'
}

export function tr(key: string, vars?: Record<string, string | number>): string {
  let s = lang.value === 'en' ? key : (BUILT_IN[lang.value]?.[key] ?? key)
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m))
  return s
}

// built-in names stored as data (layouts, views): translated if the stand's catalog knows them exactly
export function trName(name: string): string {
  return lang.value === 'en' ? name : (standCatalog.value[name] ?? name)
}

// a name in the quotation marks of the current language
export function quoted(name: string): string {
  return lang.value === 'de' ? `„${name}“` : `“${name}”`
}

// for dates and numbers
export function locale(): string {
  return lang.value === 'de' ? 'de-DE' : 'en-GB'
}

export async function setLanguage(l: string) {
  lang.value = l in LANGUAGES ? l : 'en'
  if (typeof document !== 'undefined') document.documentElement.lang = lang.value
  if (lang.value === 'en') {
    standCatalog.value = {}
    return
  }
  try {
    const r = await $fetch<{ language: string, messages: Record<string, string> }>('/api/i18n')
    standCatalog.value = r.language === lang.value ? r.messages : {}
  }
  catch {
    standCatalog.value = {}
  }
}
