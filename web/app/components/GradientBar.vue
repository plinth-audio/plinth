<script setup lang="ts">
// Edit a gradient: bar with colour stops. Tap the bar = new stop, drag a stop = move it,
// selected stop: colour (with opacity) and remove. Sends at most every 150 ms while dragging.
import type { ColorValue, GradientStop, Palette } from '~/types'
import { colorAt, css, gradientCss } from '~/utils/color'

const MAX_STOPS = 6
const props = defineProps<{ value: GradientStop[], palette?: Palette | null, dynamic?: boolean }>()
const emit = defineEmits<{ change: [v: GradientStop[]] }>()

const local = ref<GradientStop[] | null>(null)
const stops = computed(() => local.value ?? props.value)
const sel = ref(Math.min(1, props.value.length - 1))
watch(() => props.value.length, (n) => { if (sel.value >= n) sel.value = n - 1 })

let timer: ReturnType<typeof setTimeout> | null = null
function send(next: GradientStop[], now = false) {
  local.value = next
  if (now) {
    // send sorted (as the stand saves it) and keep the selection on the same stop
    const chosen = next[sel.value]
    const sorted = [...next].sort((a, b) => a.pos - b.pos)
    sel.value = Math.max(0, sorted.indexOf(chosen!))
    local.value = sorted
    if (timer) clearTimeout(timer)
    timer = null
    emit('change', sorted)
    return
  }
  if (!timer) {
    timer = setTimeout(() => {
      timer = null
      if (local.value) emit('change', local.value)
    }, 150)
  }
}
watch(() => props.value, () => { if (!timer && !dragging.value) local.value = null })

const bar = ref<HTMLElement | null>(null)
const posAt = (x: number) => {
  const r = bar.value!.getBoundingClientRect()
  return Math.round(Math.max(0, Math.min(100, ((x - r.left) / r.width) * 100)))
}

function addAt(ev: PointerEvent) {
  if (stops.value.length >= MAX_STOPS) return
  const pos = posAt(ev.clientX)
  const next = [...stops.value, { pos, ...colorAt(stops.value, pos, props.palette) }]
  sel.value = next.length - 1
  send(next, true)
}

const dragging = ref(false)
function grab(ev: PointerEvent, i: number) {
  ev.stopPropagation()
  sel.value = i
  const el = ev.currentTarget as HTMLElement
  el.setPointerCapture(ev.pointerId)
  dragging.value = true
  const move = (e: PointerEvent) => {
    const next = stops.value.map((s, k) => (k === i ? { ...s, pos: posAt(e.clientX) } : s))
    send(next)
  }
  const up = () => {
    dragging.value = false
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
    if (local.value) send(local.value, true)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}
function key(ev: KeyboardEvent, i: number) {
  sel.value = i
  if ((ev.key === 'Delete' || ev.key === 'Backspace') && stops.value.length > 2) {
    ev.preventDefault()
    return remove()
  }
  const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[ev.key]
  if (!d) return
  ev.preventDefault()
  const step = ev.shiftKey ? 10 : 1
  send(stops.value.map((s, k) => (k === i ? { ...s, pos: Math.max(0, Math.min(100, s.pos + d * step)) } : s)))
}

const cur = computed(() => stops.value[sel.value])
function setColor(v: ColorValue) {
  send(stops.value.map((s, k) => (k === sel.value ? { ...s, ...v } : s)), true)
}
function remove() {
  if (stops.value.length <= 2) return
  const next = stops.value.filter((_, k) => k !== sel.value)
  sel.value = Math.max(0, sel.value - 1)
  send(next, true)
}
function reverse() {
  send(stops.value.map(s => ({ ...s, pos: 100 - s.pos })), true)
}

const sorted = computed(() => [...stops.value].sort((a, b) => a.pos - b.pos))
</script>

<template>
  <div class="gb">
    <div ref="bar" class="bar checker" :title="tr('Tap to add a stop')" @pointerdown="addAt">
      <span class="fill" :style="{ background: gradientCss(sorted, palette) }" />
      <button
        v-for="(s, i) in stops"
        :key="i"
        type="button"
        class="stop"
        :class="{ on: i === sel }"
        :style="{ left: `${s.pos}%` }"
        :aria-label="tr('Colour stop at {pos} %', { pos: s.pos })"
        :aria-pressed="i === sel"
        @pointerdown="grab($event, i)"
        @keydown="key($event, i)"
      >
        <span class="chk"><span :style="{ background: css(s, palette) }" /></span>
      </button>
    </div>

    <div v-if="cur" class="card">
      <div class="top">
        <span class="lab">{{ tr('Stop at {pos} %', { pos: Math.round(cur.pos) }) }}</span>
        <button type="button" class="link" @click="reverse">
          Umkehren
        </button>
        <button type="button" class="link danger" :disabled="stops.length <= 2" @click="remove">
          {{ tr('Remove') }}
        </button>
      </div>
      <ColorField :value="cur" :palette="palette" :dynamic="dynamic" :label="tr('Colour of the stop')" @change="setColor" />
    </div>
  </div>
</template>

<style scoped>
.gb { display: flex; flex-direction: column; gap: 14px; width: 100%; }
.bar { position: relative; height: 30px; border-radius: 8px; margin: 4px 12px 10px; cursor: copy; touch-action: none; }
.checker {
  background-color: #fff; background-image: conic-gradient(#d1d1d6 25%, #fff 0 50%, #d1d1d6 0 75%, #fff 0); background-size: 10px 10px;
}
.fill { position: absolute; inset: 0; border-radius: 8px; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.12); }
.stop {
  position: absolute; bottom: -12px; width: 24px; height: 24px; margin-left: -12px; padding: 2px; border-radius: 50%;
  background: #fff; border: 0; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35); cursor: grab; touch-action: none;
}
.stop.on { box-shadow: 0 0 0 3px var(--accent), 0 1px 4px rgba(0, 0, 0, 0.35); z-index: 1; }
.stop:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.stop .chk {
  display: block; width: 100%; height: 100%; border-radius: 50%; overflow: hidden;
  background-color: #fff; background-image: conic-gradient(#d1d1d6 25%, #fff 0 50%, #d1d1d6 0 75%, #fff 0); background-size: 6px 6px;
}
.stop .chk span { display: block; width: 100%; height: 100%; }
.card { display: flex; flex-direction: column; gap: 10px; padding: 12px; background: var(--fill); border-radius: 12px; }
.card :deep(.sw) { background: var(--card); }
.top { display: flex; align-items: center; gap: 4px; }
.lab { flex: 1; font-weight: 600; font-size: 14px; }
.link { border: 0; background: none; color: var(--accent); font: inherit; font-size: 13px; cursor: pointer; padding: 4px 6px; border-radius: 6px; }
.link.danger { color: var(--danger); }
.link:disabled { opacity: 0.35; cursor: default; }
</style>
