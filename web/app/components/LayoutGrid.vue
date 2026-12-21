<script setup lang="ts">
// The display as a grid (24 × 6). Below lies the real live picture from the stand, above it the frames of the widgets:
// drag = move, corners = resize, arrow keys = move, Shift+arrows = size.
// While dragging it is checked locally (red = does not fit); it is only saved when released.
// Floating widgets (notification) lie above the others and may cover them.
import type { Effect, Widget } from '~/types'
import { type Box, COLS, ROWS, clampBox, problem, sameRect } from '~/utils/layout'

const props = defineProps<{
  widgets: Widget[]
  effects: Record<string, Effect>
  selected: string | null
  preview: string | null
  ghost?: (Box & { ok: boolean }) | null // a widget from the bar is being dragged in
}>()
const emit = defineEmits<{
  select: [id: string | null]
  change: [widgets: Widget[]]
  remove: [id: string]
  problem: [msg: string]
}>()

const grid = ref<HTMLElement | null>(null)

type Edge = 'move' | 'nw' | 'ne' | 'sw' | 'se'
interface Drag { id: string, edge: Edge, px: number, py: number, orig: Widget, moved: boolean, pointer: number }
const at = (w: Widget) => w
const floating = (w: Widget) => !!props.effects[w.type]?.floating
const drag = ref<Drag | null>(null)
const draft = ref<Widget[] | null>(null)
const draftProblem = ref('')

const shown = computed(() => draft.value ?? props.widgets)
const pct = (w: Box) => ({
  left: `${(w.x / COLS) * 100}%`,
  top: `${(w.y / ROWS) * 100}%`,
  width: `${(w.w / COLS) * 100}%`,
  height: `${(w.h / ROWS) * 100}%`,
})

function cellSize() {
  const r = grid.value!.getBoundingClientRect()
  return { cw: r.width / COLS, ch: r.height / ROWS, r }
}

// for the widget bar: which cell is under the pointer?
function cellAt(clientX: number, clientY: number) {
  if (!grid.value) return null
  const { cw, ch, r } = cellSize()
  if (clientX < r.left || clientX > r.right || clientY < r.top || clientY > r.bottom) return null
  return { x: Math.min(COLS - 1, Math.floor((clientX - r.left) / cw)), y: Math.min(ROWS - 1, Math.floor((clientY - r.top) / ch)) }
}
defineExpose({ cellAt })

function resized(o: Widget, edge: Edge, dc: number, dr: number): Widget {
  const e = props.effects[o.type]
  const min = e?.min_size ?? [1, 1]
  let { x, y, w, h } = o
  if (edge === 'move') return clampBox({ ...o, x: o.x + dc, y: o.y + dr })
  if (edge.includes('e')) w = o.w + dc
  if (edge.includes('w')) w = o.w - dc
  if (edge.includes('s')) h = o.h + dr
  if (edge.includes('n')) h = o.h - dr
  w = Math.max(min[0], Math.min(COLS, w))
  h = Math.max(min[1], Math.min(ROWS, h))
  if (e?.aspect) { // fixed aspect ratio (cells are square)
    const s = Math.abs(dc) >= Math.abs(dr) ? w : Math.round(h * e.aspect)
    w = Math.max(min[0], Math.min(COLS, s))
    h = Math.max(min[1], Math.min(ROWS, Math.round(w / e.aspect)))
    w = Math.round(h * e.aspect)
  }
  if (edge.includes('w')) x = o.x + o.w - w
  if (edge.includes('n')) y = o.y + o.h - h
  x = Math.max(0, Math.min(COLS - w, x))
  y = Math.max(0, Math.min(ROWS - h, y))
  return { ...o, x, y, w, h }
}

function onDown(ev: PointerEvent, w: Widget, edge: Edge) {
  if (ev.button !== 0) return
  ev.preventDefault()
  ev.stopPropagation()
  emit('select', w.id)
  const el = ev.currentTarget as HTMLElement
  ;(el.closest('.box') as HTMLElement | null)?.focus({ preventScroll: true }) // so that the arrow keys work afterwards
  el.setPointerCapture(ev.pointerId)
  drag.value = { id: w.id, edge, px: ev.clientX, py: ev.clientY, orig: { ...at(w) }, moved: false, pointer: ev.pointerId }
}

function onMove(ev: PointerEvent) {
  const d = drag.value
  if (!d || ev.pointerId !== d.pointer) return
  const { cw, ch } = cellSize()
  const dc = Math.round((ev.clientX - d.px) / cw)
  const dr = Math.round((ev.clientY - d.py) / ch)
  if (!d.moved && Math.hypot(ev.clientX - d.px, ev.clientY - d.py) < 4) return
  d.moved = true
  const next = resized(d.orig, d.edge, dc, dr)
  draft.value = props.widgets.map(w => (w.id === d.id ? { ...w, x: next.x, y: next.y, w: next.w, h: next.h } : w))
  draftProblem.value = problem(draft.value, props.effects)
}

function onUp(ev: PointerEvent) {
  const d = drag.value
  if (!d || ev.pointerId !== d.pointer) return
  drag.value = null
  const result = draft.value
  const msg = draftProblem.value
  draft.value = null
  draftProblem.value = ''
  if (!d.moved || !result) return
  const now = at(result.find(w => w.id === d.id)!)
  if (sameRect(now, d.orig)) return
  if (msg) emit('problem', `${msg} – ${tr('reset.')}`)
  else emit('change', result)
}

function onKey(ev: KeyboardEvent, w: Widget) {
  const dirs: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
  if (ev.key in dirs) {
    ev.preventDefault()
    const [dc, dr] = dirs[ev.key]!
    const cur = at(w)
    const next = resized(cur, ev.shiftKey ? 'se' : 'move', dc, dr)
    const list = props.widgets.map(x => (x.id === w.id ? { ...x, x: next.x, y: next.y, w: next.w, h: next.h } : x))
    const msg = problem(list, props.effects)
    if (msg) emit('problem', msg)
    else if (!sameRect(next, cur)) emit('change', list)
  }
  else if (ev.key === 'Delete' || ev.key === 'Backspace') {
    ev.preventDefault()
    emit('remove', w.id)
  }
  else if (ev.key === 'Escape') {
    emit('select', null)
  }
}

function label(w: Widget) {
  return props.effects[w.type]?.name ?? w.type
}
</script>

<template>
  <div class="frame">
    <div
      ref="grid"
      class="grid"
      role="application"
      :aria-label="tr('Display grid: click, drag or move widgets with the arrow keys')"
      @pointerdown.self="emit('select', null)"
    >
      <img v-if="preview" :src="preview" alt="" class="live" draggable="false">
      <svg class="gridlines" viewBox="0 0 24 6" preserveAspectRatio="none" aria-hidden="true">
        <line v-for="c in 23" :key="'c' + c" :x1="c" :x2="c" y1="0" y2="6" :class="{ major: c % 6 === 0 }" />
        <line v-for="r in 5" :key="'r' + r" x1="0" x2="24" :y1="r" :y2="r" :class="{ major: r === 3 }" />
      </svg>

      <div
        v-for="(w, i) in shown"
        :key="w.id"
        class="box"
        :class="{
          sel: w.id === selected,
          float: floating(w),
          hidden: w.hidden,
          active: drag?.id === w.id && drag.moved,
          bad: drag?.id === w.id && !!draftProblem,
          missing: w.available === false,
        }"
        :style="{ ...pct(at(w)), zIndex: i + 1 }"
        tabindex="0"
        :aria-label="`${label(w)}, ${tr('{w} × {h} cells', { w: at(w).w, h: at(w).h })}, ${tr('column {c}, row {r}', { c: at(w).x + 1, r: at(w).y + 1 })}${floating(w) ? `, ${tr('floats above others')}` : ''}${w.hidden ? `, ${tr('hidden')}` : ''}`"
        :aria-pressed="w.id === selected"
        @pointerdown="onDown($event, w, 'move')"
        @pointermove="onMove"
        @pointerup="onUp"
        @pointercancel="onUp"
        @keydown="onKey($event, w)"
        @focus="emit('select', w.id)"
      >
        <span class="tag">
          <WidgetIcon :type="w.type" :size="14" />
          {{ label(w) }}<template v-if="w.hidden"> · ausgeblendet</template><template v-if="w.id === selected"> · {{ at(w).w }} × {{ at(w).h }}</template>
        </span>
        <template v-if="w.id === selected">
          <span
            v-for="c in (['nw', 'ne', 'sw', 'se'] as const)"
            :key="c"
            class="handle"
            :class="c"
            aria-hidden="true"
            @pointerdown="onDown($event, w, c)"
            @pointermove="onMove"
            @pointerup="onUp"
            @pointercancel="onUp"
          />
        </template>
      </div>

      <div v-if="ghost" class="ghost" :class="{ bad: !ghost.ok }" :style="pct(ghost)" aria-hidden="true" />
    </div>
    <p v-if="draftProblem" class="hint bad" role="status">
      {{ draftProblem }}
    </p>
  </div>
</template>

<style scoped>
.frame { background: #1d1d1f; border-radius: 16px; padding: 12px; box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12); position: relative; }
.grid {
  position: relative; aspect-ratio: 4 / 1; background: #000; border-radius: 4px; overflow: hidden;
  touch-action: none; isolation: isolate; /* own stacking context: the widgets' z-index stays inside the grid */ user-select: none; -webkit-user-select: none;
}
.live { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: fill; pointer-events: none; }
/* grid lines: thin lines at the cell borders, every 6th column and the middle a bit stronger */
.gridlines { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
.gridlines line { stroke: rgba(255, 255, 255, 0.09); stroke-width: 1px; vector-effect: non-scaling-stroke; shape-rendering: crispEdges; }
.gridlines line.major { stroke: rgba(255, 255, 255, 0.18); }

.box {
  position: absolute; z-index: 1; border-radius: 6px; cursor: grab;
  outline: 1px dashed rgba(255, 255, 255, 0.28); outline-offset: -3px;
  transition: left 0.08s, top 0.08s, width 0.08s, height 0.08s;
}
.box:hover { outline: 1px solid rgba(255, 255, 255, 0.55); }
.box:focus-visible { outline: 2px solid #2997ff; }
.box.sel { outline: 2px solid #2997ff; outline-offset: -2px; z-index: 100 !important; } /* to the front for editing */
.box.active { background: rgba(41, 151, 255, 0.18); cursor: grabbing; transition: none; z-index: 101 !important; }
.box.bad { outline-color: #ff453a; background: rgba(255, 69, 58, 0.18); }
.box.float { /* floats above the others: own colour, label at the bottom, so that both stay readable */
  outline: 1px dashed rgba(255, 214, 10, 0.7);
  background: repeating-linear-gradient(135deg, rgba(255, 214, 10, 0.08) 0 6px, transparent 6px 12px);
}
.box.float .tag { top: auto; bottom: 6px; background: rgba(120, 95, 0, 0.85); }
.box.hidden { outline: 1px dashed rgba(255, 255, 255, 0.35); pointer-events: none; }
.box.hidden .tag { opacity: 0.6; }
.box.missing { background: rgba(255, 69, 58, 0.12); }

.tag {
  position: absolute; left: 6px; top: 6px; display: inline-flex; align-items: center; gap: 5px; max-width: calc(100% - 12px);
  padding: 2px 7px; border-radius: 6px; font-size: 12px; font-weight: 600; line-height: 18px; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; color: #fff; background: rgba(0, 0, 0, 0.55); pointer-events: none;
  opacity: 0; transition: opacity 0.15s;
}
.box:hover .tag, .box.sel .tag, .box.float .tag, .box:focus-visible .tag { opacity: 1; }
.box.sel .tag { background: #2997ff; }

.handle {
  position: absolute; width: 26px; height: 26px; margin: -13px; touch-action: none; z-index: 4;
}
.handle::after {
  content: ""; position: absolute; inset: 7px; border-radius: 4px; background: #fff; border: 2px solid #2997ff;
}
.handle.nw { left: 2px; top: 2px; cursor: nwse-resize; }
.handle.ne { right: 2px; top: 2px; cursor: nesw-resize; }
.handle.sw { left: 2px; bottom: 2px; cursor: nesw-resize; }
.handle.se { right: 2px; bottom: 2px; cursor: nwse-resize; }
@media (pointer: coarse) {
  .handle { width: 36px; height: 36px; margin: -18px; }
  .handle::after { inset: 10px; }
}

/* phone: the grid is small – slimmer labels */
@media (max-width: 820px) {
  .frame { padding: 6px; border-radius: 12px; }
  .tag { font-size: 10px; line-height: 14px; padding: 0 4px; left: 3px; top: 3px; gap: 3px; }
  .box.float .tag { bottom: 3px; }
}

.ghost {
  position: absolute; border: 2px dashed #2997ff; border-radius: 8px; background: rgba(41, 151, 255, 0.2); pointer-events: none;
}
.ghost.bad { border-color: #ff453a; background: rgba(255, 69, 58, 0.18); }

.hint { position: absolute; left: 24px; bottom: 20px; margin: 0; padding: 4px 10px; border-radius: 8px; font-size: 13px; }
.hint.bad { background: #ff453a; color: #fff; }
</style>
