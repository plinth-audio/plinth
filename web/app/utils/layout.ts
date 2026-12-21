// Rules of the grid – the same as in the backend (app/plinth/layout.py), so that the editor can already show
// while dragging whether a position fits. The stand still checks for itself when saving.
import type { Effect, Layout, StandState, Widget } from '~/types'

export const COLS = 24
export const ROWS = 6
export const MAX_WIDGETS = 12
export const MAX_LAYOUTS = 5
export const STATES: StandState[] = ['muted', 'idle', 'track', 'no_track'] // order = priority

// English; translated where shown (tr)
export const STATE_LABELS: Record<StandState, string> = {
  muted: 'Microphone muted',
  idle: 'Idle',
  track: 'Song recognized',
  no_track: 'Song not recognized',
}

export const STATE_HELP: Record<StandState, string> = {
  muted: 'The microphone is switched off on the stand (button on the left).',
  idle: 'For a while only silence, background noise or conversation.',
  track: 'Music is playing and the title is known (music recognition).',
  no_track: 'Music is playing, but the title is not known – also when recognition is off.',
}

export type Box = Pick<Widget, 'x' | 'y' | 'w' | 'h'> & { type?: string, id?: string, hidden?: boolean }

export const sameRect = (a: Box, b: Box) => a.x === b.x && a.y === b.y && a.w === b.w && a.h === b.h

export function overlap(a: Box, b: Box) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
}

export function clampBox<T extends Box>(b: T, min: [number, number] = [1, 1]): T {
  const w = Math.max(min[0], Math.min(COLS, b.w))
  const h = Math.max(min[1], Math.min(ROWS, b.h))
  return { ...b, w, h, x: Math.max(0, Math.min(COLS - w, b.x)), y: Math.max(0, Math.min(ROWS - h, b.y)) }
}

const floats = (w: Box, effects: Record<string, Effect>) => !!(w.type && effects[w.type]?.floating)

// layout that is shown in state `state` (the first one takes all others)
export function resolve(layouts: Layout[], state: StandState): Layout | undefined {
  return layouts.slice(1).find(l => l.states.includes(state)) ?? layouts[0]
}

// Why does a layout not fit? Empty = fits. Overlapping is allowed (layers), only the edge and minimum size count.
export function problem(widgets: Box[], effects: Record<string, Effect>, ignoreMin = false): string {
  for (const w of widgets) {
    const e = w.type ? effects[w.type] : undefined
    if (w.x < 0 || w.y < 0 || w.x + w.w > COLS || w.y + w.h > ROWS) return tr('"{name}" sticks out of the display', { name: e?.name ?? w.type ?? '' })
    if (!ignoreMin && e && (w.w < e.min_size[0] || w.h < e.min_size[1]))
      return tr('"{name}" needs at least {w} × {h} cells', { name: e.name, w: e.min_size[0], h: e.min_size[1] })
  }
  return ''
}

// Largest free position for a new widget, at the wanted place if possible (otherwise anywhere); null = all taken
// (then it may still go on top as the topmost layer). Floating and hidden widgets are no obstacle.
export function findSpot(widgets: Box[], e: Effect, at?: { x: number, y: number }, effects: Record<string, Effect> = {}): Box | null {
  const sizes: [number, number][] = []
  for (let w = e.min_size[0]; w <= e.default_size[0]; w++)
    for (let h = e.min_size[1]; h <= e.default_size[1]; h++) sizes.push([w, h])
  sizes.sort((a, b) => b[0] * b[1] - a[0] * a[1] || b[1] - a[1])
  const solid = e.floating ? [] : widgets.filter(o => !floats(o, effects) && !o.hidden)
  const fits = (c: Box) => solid.every(o => !overlap(c, o))
  for (const [w, h] of sizes) {
    if (at) { // wanted place: put the widget so that the point lies inside
      for (let dy = 0; dy < h; dy++) {
        for (let dx = 0; dx < w; dx++) {
          const c = clampBox({ x: at.x - dx, y: at.y - dy, w, h })
          if (c.x <= at.x && at.x < c.x + w && c.y <= at.y && at.y < c.y + h && fits(c)) return c
        }
      }
      continue
    }
    for (let y = 0; y + h <= ROWS; y++)
      for (let x = 0; x + w <= COLS; x++) {
        const c = { x, y, w, h }
        if (fits(c)) return c
      }
  }
  return null
}
