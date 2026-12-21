<script setup lang="ts">
// Colour picker: colour area, hue, opacity, hex – or a colour from the palette (changes with the song for
// "From the cover"). Reports every change right away (update); the caller throttles sending.
import type { ColorValue, Palette } from '~/types'
import { SCHEME_COLORS, hexToRgb, hsvToRgb, isScheme, recentColors, rememberColor, resolveHex, rgbToHex, rgbToHsv } from '~/utils/color'

const props = defineProps<{ value: ColorValue, palette?: Palette | null, dynamic?: boolean }>()
const emit = defineEmits<{ update: [v: ColorValue], close: [] }>()

const hsv = ref<[number, number, number]>([0, 0, 0])
function syncFrom(v: ColorValue) {
  const [r, g, b] = hexToRgb(resolveHex(v.color, props.palette))
  const next = rgbToHsv(r, g, b)
  if (next[1] === 0 || next[2] === 0) next[0] = hsv.value[0] // Grau/Schwarz: Farbton behalten
  hsv.value = next
}
syncFrom(props.value)
watch(() => props.value, (v) => {
  const [r, g, b] = hsvToRgb(...hsv.value)
  if (isScheme(v.color) || rgbToHex(r, g, b) !== v.color) syncFrom(v)
})

const hex = computed(() => resolveHex(props.value.color, props.palette))
const hueColor = computed(() => rgbToHex(...hsvToRgb(hsv.value[0], 1, 1)))
const recent = ref<string[]>([])
onMounted(() => (recent.value = recentColors()))

function setOwn() {
  const c = rgbToHex(...hsvToRgb(...hsv.value))
  emit('update', { color: c, alpha: props.value.alpha })
}

// dragging on the area and the sliders
function track(ev: PointerEvent, el: HTMLElement, apply: (fx: number, fy: number) => void) {
  const r = el.getBoundingClientRect()
  const move = (e: PointerEvent) => apply(
    Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
    Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
  )
  move(ev)
  el.setPointerCapture(ev.pointerId)
  const up = () => {
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
    if (!isScheme(props.value.color)) rememberColor(props.value.color)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}
function onSv(ev: PointerEvent) {
  track(ev, ev.currentTarget as HTMLElement, (x, y) => {
    hsv.value = [hsv.value[0], x, 1 - y]
    setOwn()
  })
}
function onHue(ev: PointerEvent) {
  track(ev, ev.currentTarget as HTMLElement, (x) => {
    hsv.value = [Math.min(359.9, x * 360), hsv.value[1], hsv.value[2]]
    setOwn()
  })
}
function onAlpha(ev: PointerEvent) {
  track(ev, ev.currentTarget as HTMLElement, x => emit('update', { ...props.value, alpha: Math.round(x * 100) }))
}
function keyStep(ev: KeyboardEvent, what: 'hue' | 'alpha') {
  const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[ev.key]
  if (!d) return
  ev.preventDefault()
  const big = ev.shiftKey ? 10 : 1
  if (what === 'alpha') emit('update', { ...props.value, alpha: Math.max(0, Math.min(100, props.value.alpha + d * big)) })
  else {
    hsv.value = [(hsv.value[0] + d * big * 3 + 360) % 360, hsv.value[1], hsv.value[2]]
    setOwn()
  }
}

function onHex(ev: Event) {
  let t = (ev.target as HTMLInputElement).value.trim()
  if (!t.startsWith('#')) t = `#${t}`
  if (/^#[0-9a-f]{3}$/i.test(t)) t = `#${t[1]}${t[1]}${t[2]}${t[2]}${t[3]}${t[3]}`
  if (!/^#[0-9a-f]{6}$/i.test(t)) return ((ev.target as HTMLInputElement).value = hex.value)
  rememberColor(t.toLowerCase())
  emit('update', { color: t.toLowerCase(), alpha: props.value.alpha })
}
function onPct(ev: Event) {
  const n = Number((ev.target as HTMLInputElement).value)
  if (Number.isFinite(n)) emit('update', { ...props.value, alpha: Math.max(0, Math.min(100, Math.round(n))) })
}
function pick(color: string) {
  if (!isScheme(color)) rememberColor(color)
  emit('update', { color, alpha: props.value.alpha })
}

const root = ref<HTMLElement | null>(null)
function outside(ev: PointerEvent) {
  if (root.value && !root.value.contains(ev.target as Node)) emit('close')
}
onMounted(() => setTimeout(() => document.addEventListener('pointerdown', outside), 0))
onBeforeUnmount(() => document.removeEventListener('pointerdown', outside))
</script>

<template>
  <div ref="root" class="picker" role="dialog" :aria-label="tr('Choose a colour')" @keydown.esc.stop="emit('close')">
    <div
      class="sv"
      :style="{ backgroundColor: hueColor }"
      role="slider"
      :aria-label="tr('Saturation and brightness')"
      :aria-valuetext="hex"
      @pointerdown="onSv"
    >
      <span class="knob" :style="{ left: `${hsv[1] * 100}%`, top: `${(1 - hsv[2]) * 100}%`, background: hex }" />
    </div>
    <div
      class="bar hue"
      role="slider"
      tabindex="0"
      aria-label="Farbton"
      :aria-valuenow="Math.round(hsv[0])"
      aria-valuemin="0"
      aria-valuemax="360"
      @pointerdown="onHue"
      @keydown="keyStep($event, 'hue')"
    >
      <span class="thumb" :style="{ left: `${hsv[0] / 3.6}%`, background: hueColor }" />
    </div>
    <div
      class="bar alpha checker"
      role="slider"
      tabindex="0"
      :aria-label="tr('Opacity')"
      :aria-valuenow="value.alpha"
      aria-valuemin="0"
      aria-valuemax="100"
      @pointerdown="onAlpha"
      @keydown="keyStep($event, 'alpha')"
    >
      <span class="fade" :style="{ background: `linear-gradient(90deg, transparent, ${hex})` }" />
      <span class="thumb" :style="{ left: `${value.alpha}%` }" />
    </div>

    <div class="vals">
      <span class="prev checker"><span :style="{ background: hex, opacity: value.alpha / 100 }" /></span>
      <input class="hex" :value="hex" aria-label="Hex-Farbwert" maxlength="7" spellcheck="false" @change="onHex">
      <label class="pct">
        <input type="number" min="0" max="100" :value="value.alpha" :aria-label="tr('Opacity in per cent')" @change="onPct">
        <span>%</span>
      </label>
    </div>

    <div class="sect">
      <span class="cap">{{ dynamic ? tr('From the cover') : tr('From the palette') }}</span>
      <div class="chips">
        <button
          v-for="c in SCHEME_COLORS"
          :key="c.id"
          type="button"
          class="chip"
          :class="{ on: value.color === c.id }"
          :title="dynamic ? tr('{name} of the cover – changes with the song', { name: tr(c.name) }) : tr('{name} of the palette', { name: tr(c.name) })"
          :aria-label="tr(c.name)"
          @click="pick(c.id)"
        >
          <span :style="{ background: resolveHex(c.id, palette) }" />
        </button>
      </div>
    </div>
    <div v-if="recent.length" class="sect">
      <span class="cap">{{ tr('Recently used') }}</span>
      <div class="chips">
        <button
          v-for="c in recent"
          :key="c"
          type="button"
          class="chip"
          :class="{ on: value.color === c }"
          :aria-label="c"
          @click="pick(c)"
        >
          <span :style="{ background: c }" />
        </button>
      </div>
    </div>
    <p v-if="dynamic" class="note">
      {{ tr('Colours from the cover change with every song.') }}
    </p>
  </div>
</template>

<style scoped>
.picker {
  position: absolute; z-index: 200; width: 264px; padding: 12px; display: flex; flex-direction: column; gap: 10px;
  background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: 0 12px 40px rgba(0, 0, 0, 0.25);
}
.sv {
  position: relative; height: 150px; border-radius: 8px; cursor: crosshair; touch-action: none;
  background-image: linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, transparent);
}
.knob {
  position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%;
  border: 3px solid #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.3), 0 1px 4px rgba(0, 0, 0, 0.4); pointer-events: none;
}
.bar { position: relative; height: 14px; border-radius: 7px; cursor: pointer; touch-action: none; }
.bar:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.hue { background: linear-gradient(90deg, #f00, #ff0 17%, #0f0 33%, #0ff 50%, #00f 67%, #f0f 83%, #f00); }
.fade { position: absolute; inset: 0; border-radius: 7px; }
.thumb {
  position: absolute; top: 50%; width: 20px; height: 20px; margin: -10px 0 0 -10px; border-radius: 50%;
  border: 3px solid #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.25), 0 1px 4px rgba(0, 0, 0, 0.35); pointer-events: none;
}
.alpha .thumb { background: transparent; }
.checker {
  background-color: #fff;
  background-image: conic-gradient(#d1d1d6 25%, #fff 0 50%, #d1d1d6 0 75%, #fff 0);
  background-size: 10px 10px;
}
.vals { display: flex; align-items: center; gap: 8px; }
.prev { width: 28px; height: 28px; border-radius: 7px; overflow: hidden; flex: none; border: 1px solid var(--line); }
.prev span { display: block; width: 100%; height: 100%; }
.hex, .pct input {
  font: inherit; font-variant-numeric: tabular-nums; color: inherit; background: var(--fill); border: 0; border-radius: 8px;
  padding: 6px 8px; min-width: 0;
}
.hex { flex: 1; text-transform: uppercase; }
.pct { display: flex; align-items: center; gap: 4px; }
.pct input { width: 62px; }
.hex:focus-visible, .pct input:focus-visible { outline: 3px solid var(--accent); }
.sect { display: flex; flex-direction: column; gap: 6px; }
.cap { font-size: 12px; color: var(--muted); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { width: 26px; height: 26px; padding: 2px; border-radius: 50%; border: 2px solid transparent; background: none; cursor: pointer; }
.chip span { display: block; width: 100%; height: 100%; border-radius: 50%; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.15); }
.chip.on { border-color: var(--accent); }
.chip:focus-visible { outline: 3px solid var(--accent); }
.note { margin: 0; font-size: 12px; color: var(--muted); }
</style>
