// Colours for the colour picker and gradients. Colour values as on the stand: {color: '#rrggbb' | 'top' | 'bottom' | 'peak', alpha: 0–100}
import type { ColorValue, GradientStop, Palette } from '~/types'

export const SCHEME_COLORS = [
  { id: 'top', name: 'Colour 1' },
  { id: 'bottom', name: 'Colour 2' },
  { id: 'peak', name: 'Colour 3' },
] as const

export const isScheme = (c: string) => !c.startsWith('#')

export function hexToRgb(hex: string): [number, number, number] {
  const n = Number.parseInt(hex.slice(1, 7), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

export const rgbToHex = (r: number, g: number, b: number) =>
  `#${[r, g, b].map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')}`

// palette colour or own colour → #rrggbb
export function resolveHex(c: string, palette?: Palette | null): string {
  if (!isScheme(c)) return c
  return (palette?.[c as 'top' | 'bottom' | 'peak']) ?? '#ffffff'
}

export function css(v: ColorValue, palette?: Palette | null) {
  const [r, g, b] = hexToRgb(resolveHex(v.color, palette))
  return `rgba(${r}, ${g}, ${b}, ${v.alpha / 100})`
}

export function gradientCss(stops: GradientStop[], palette?: Palette | null, dir = '90deg') {
  return `linear-gradient(${dir}, ${stops.map(s => `${css(s, palette)} ${s.pos}%`).join(', ')})`
}

// colour at position pos (0–100) – for new stops
export function colorAt(stops: GradientStop[], pos: number, palette?: Palette | null): ColorValue {
  const s = [...stops].sort((a, b) => a.pos - b.pos)
  const right = s.findIndex(x => x.pos >= pos)
  if (right <= 0) return { color: resolveHex(s[Math.max(0, right)]!.color, palette), alpha: s[Math.max(0, right)]!.alpha }
  const a = s[right - 1]!
  const b = s[right]!
  const t = b.pos === a.pos ? 0 : (pos - a.pos) / (b.pos - a.pos)
  const ca = hexToRgb(resolveHex(a.color, palette))
  const cb = hexToRgb(resolveHex(b.color, palette))
  return {
    color: rgbToHex(ca[0] + (cb[0] - ca[0]) * t, ca[1] + (cb[1] - ca[1]) * t, ca[2] + (cb[2] - ca[2]) * t),
    alpha: Math.round(a.alpha + (b.alpha - a.alpha) * t),
  }
}

// HSV (h 0–360, s/v 0–1)
export function rgbToHsv(r: number, g: number, b: number): [number, number, number] {
  r /= 255; g /= 255; b /= 255
  const max = Math.max(r, g, b)
  const d = max - Math.min(r, g, b)
  let h = 0
  if (d) {
    if (max === r) h = ((g - b) / d) % 6
    else if (max === g) h = (b - r) / d + 2
    else h = (r - g) / d + 4
  }
  return [(h * 60 + 360) % 360, max ? d / max : 0, max]
}

export function hsvToRgb(h: number, s: number, v: number): [number, number, number] {
  const f = (n: number) => {
    const k = (n + h / 60) % 6
    return (v - v * s * Math.max(0, Math.min(k, 4 - k, 1))) * 255
  }
  return [f(5), f(3), f(1)]
}

// recently used own colours (only in this browser)
const RECENT_KEY = 'plinth.recentColors'
export function recentColors(): string[] {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]').filter((c: unknown) => typeof c === 'string').slice(0, 8)
  } catch { return [] }
}
export function rememberColor(hex: string) {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify([hex, ...recentColors().filter(c => c !== hex)].slice(0, 8)))
  } catch { /* private mode or similar */ }
}
