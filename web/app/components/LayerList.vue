<script setup lang="ts">
// Layers of a layout: the top one is in front. Dragging the handle (or arrow keys on the handle) changes the order,
// the eye hides, tapping selects the widget (also one that is completely covered in the grid).
import type { Effect, Widget } from '~/types'

const props = defineProps<{ widgets: Widget[], effects: Record<string, Effect>, selected: string | null }>()
const emit = defineEmits<{ select: [id: string], reorder: [list: Widget[]], hide: [id: string, hidden: boolean] }>()

// shown from top to bottom = list backwards
const rows = computed(() => [...props.widgets].reverse())
const name = (w: Widget) => props.effects[w.type]?.name ?? w.type
function sub(w: Widget) {
  const parts: string[] = []
  if (w.type === 'fill') parts.push(w.settings.mode === 'color' ? tr('Colour') : tr('Gradient'))
  if (w.blend === 'lighten') parts.push(tr('Lighten'))
  if ((w.opacity ?? 100) < 100) parts.push(`${w.opacity} %`)
  if (w.available === false) parts.push(tr('missing'))
  return parts.join(' · ')
}

// ---------- dragging the handle ----------
const ROW = 48
const drag = ref<{ id: string, from: number, dy: number } | null>(null)
const target = computed(() => {
  const d = drag.value
  if (!d) return -1
  return Math.max(0, Math.min(rows.value.length - 1, d.from + Math.round(d.dy / ROW)))
})
function shift(i: number) { // where row i slides while another one is dragged
  const d = drag.value
  if (!d || i === d.from) return 0
  const t = target.value
  if (d.from < t && i > d.from && i <= t) return -ROW
  if (d.from > t && i < d.from && i >= t) return ROW
  return 0
}
function grab(ev: PointerEvent, w: Widget, i: number) {
  ev.preventDefault()
  const el = ev.currentTarget as HTMLElement
  el.setPointerCapture(ev.pointerId)
  const y0 = ev.clientY
  drag.value = { id: w.id, from: i, dy: 0 }
  const move = (e: PointerEvent) => { if (drag.value) drag.value.dy = e.clientY - y0 }
  const up = () => {
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
    const d = drag.value
    const t = target.value
    drag.value = null
    if (d && t !== d.from) moveTo(d.from, t)
    else emit('select', w.id)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}
function moveTo(from: number, to: number) {
  const list = [...rows.value]
  const [w] = list.splice(from, 1)
  list.splice(to, 0, w!)
  emit('reorder', list.reverse())
  emit('select', w!.id)
}
function key(ev: KeyboardEvent, i: number) {
  const d = { ArrowUp: -1, ArrowDown: 1 }[ev.key]
  if (!d) return
  ev.preventDefault()
  const to = i + d
  if (to < 0 || to >= rows.value.length) return
  moveTo(i, to)
  nextTick(() => (document.querySelector(`[data-layer-handle="${to}"]`) as HTMLElement | null)?.focus())
}
</script>

<template>
  <section class="layers" :aria-label="tr('Layers')">
    <div class="head">
      <strong>{{ tr('Layers') }}</strong>
      <span class="muted small">{{ tr('Top is in front') }}</span>
    </div>
    <ol class="list">
      <li
        v-for="(w, i) in rows"
        :key="w.id"
        class="layer"
        :class="{ sel: w.id === selected, off: w.hidden, dragging: drag?.id === w.id }"
        :style="{ transform: drag?.id === w.id ? `translateY(${drag.dy}px)` : `translateY(${shift(i)}px)` }"
        @click.self="emit('select', w.id)"
      >
        <button
          type="button"
          class="grip"
          :data-layer-handle="i"
          :aria-label="tr('Move {name} (arrow up/down)', { name: name(w) })"
          @pointerdown="grab($event, w, i)"
          @keydown="key($event, i)"
        >
          <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden="true"><g fill="currentColor"><circle cx="3" cy="3" r="1.4" /><circle cx="9" cy="3" r="1.4" /><circle cx="3" cy="7" r="1.4" /><circle cx="9" cy="7" r="1.4" /><circle cx="3" cy="11" r="1.4" /><circle cx="9" cy="11" r="1.4" /></g></svg>
        </button>
        <button type="button" class="pick" :aria-pressed="w.id === selected" @click="emit('select', w.id)">
          <span class="ico"><WidgetIcon :type="w.type" :size="16" /></span>
          <span class="txt">
            <span class="nm">{{ name(w) }}</span>
            <span v-if="sub(w)" class="sub">{{ sub(w) }}</span>
          </span>
        </button>
        <button
          type="button"
          class="eye"
          :aria-label="w.hidden ? tr('Show {name}', { name: name(w) }) : tr('Hide {name}', { name: name(w) })"
          :aria-pressed="!w.hidden"
          @click="emit('hide', w.id, !w.hidden)"
        >
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
            <circle v-if="!w.hidden" cx="12" cy="12" r="2.6" fill="currentColor" />
            <path v-else d="M4 4l16 16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
          </svg>
        </button>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.layers { padding: 14px 10px 10px; border-bottom: 1px solid var(--line); }
.head { display: flex; align-items: baseline; justify-content: space-between; padding: 0 8px 8px; }
.head strong { font-size: 13px; letter-spacing: 0.04em; text-transform: uppercase; color: var(--muted); }
.list { list-style: none; margin: 0; padding: 0; position: relative; }
.layer {
  display: flex; align-items: center; height: 48px; border-radius: 12px; position: relative;
  transition: transform 0.15s ease; background: var(--card);
}
.layer.dragging { transition: none; z-index: 2; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.2); }
.layer.sel { background: color-mix(in srgb, var(--accent) 10%, var(--card)); box-shadow: inset 0 0 0 2px var(--accent); }
.layer.off .nm, .layer.off .ico { opacity: 0.4; }
.grip, .pick, .eye { border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }
.grip { width: 28px; height: 40px; display: grid; place-items: center; color: var(--muted); cursor: grab; touch-action: none; flex: none; }
.pick { flex: 1; align-self: stretch; height: 100%; display: flex; align-items: center; gap: 10px; min-width: 0; text-align: left; padding: 0; }
.ico { width: 30px; height: 30px; border-radius: 8px; background: var(--fill); display: grid; place-items: center; flex: none; }
.txt { display: flex; flex-direction: column; min-width: 0; }
.nm { font-size: 15px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.layer.sel .nm { font-weight: 600; }
.sub { font-size: 12px; color: var(--muted); }
.eye { width: 40px; height: 40px; display: grid; place-items: center; color: var(--muted); flex: none; }
.layer.off .eye { opacity: 0.6; }
.grip:focus-visible, .pick:focus-visible, .eye:focus-visible { outline: 3px solid var(--accent); border-radius: 8px; }
</style>
