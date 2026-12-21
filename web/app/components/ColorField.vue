<script setup lang="ts">
// Colour field with a colour picker that opens. Sends at most every 150 ms while dragging, for sure at the end.
import type { ColorValue, Palette } from '~/types'
import { SCHEME_COLORS, css, isScheme } from '~/utils/color'

const props = defineProps<{ value: ColorValue, palette?: Palette | null, dynamic?: boolean, label?: string }>()
const emit = defineEmits<{ change: [v: ColorValue] }>()

const open = ref(false)
// position of the picker: freely above the page (side panels scroll and would cut it off)
const btn = ref<HTMLElement | null>(null)
const at = ref({ left: 0, top: 0 })
function place() {
  const r = btn.value!.getBoundingClientRect()
  const W = 264
  const H = 430
  const left = Math.max(8, Math.min(window.innerWidth - W - 8, r.right - W))
  const below = r.bottom + 6
  const top = below + H < window.innerHeight ? below : Math.max(8, r.top - H - 6)
  at.value = { left, top }
}
function toggle() {
  if (open.value) return close()
  place()
  open.value = true
}
function onScroll(ev: Event) {
  if (open.value && !(ev.target instanceof Node && document.querySelector('.cf-pop')?.contains(ev.target))) close()
}
onMounted(() => window.addEventListener('scroll', onScroll, true))
onBeforeUnmount(() => window.removeEventListener('scroll', onScroll, true))
const local = ref<ColorValue | null>(null)
const shown = computed(() => local.value ?? props.value)
let timer: ReturnType<typeof setTimeout> | null = null

function update(v: ColorValue) {
  local.value = v
  if (!timer) {
    timer = setTimeout(() => {
      timer = null
      if (local.value) emit('change', local.value)
    }, 150)
  }
}
function close() {
  open.value = false
  if (timer) clearTimeout(timer)
  timer = null
  if (local.value) emit('change', local.value)
  local.value = null
}
watch(() => props.value, () => {
  if (!timer && !open.value) local.value = null
})

const name = computed(() => {
  const c = shown.value.color
  const s = SCHEME_COLORS.find(x => x.id === c)
  return isScheme(c) ? `${s ? tr(s.name) : c}${props.dynamic ? ' (Cover)' : ''}` : c.toUpperCase()
})
</script>

<template>
  <div class="cf">
    <button
      ref="btn"
      type="button"
      class="sw"
      :aria-label="`${label ?? tr('Colour')}: ${name}, ${shown.alpha} %`"
      :aria-expanded="open"
      @click="toggle"
    >
      <span class="chk"><span :style="{ background: css(shown, palette) }" /></span>
      <span class="txt">{{ name }}</span>
      <span v-if="shown.alpha < 100" class="muted">{{ shown.alpha }} %</span>
    </button>
    <Teleport to="body">
      <ColorPicker
        v-if="open"
        class="cf-pop"
        :style="{ position: 'fixed', left: `${at.left}px`, top: `${at.top}px` }"
        :value="shown"
        :palette="palette"
        :dynamic="dynamic"
        @update="update"
        @close="close"
      />
    </Teleport>
  </div>
</template>

<style scoped>
.cf { position: relative; }
.sw {
  display: inline-flex; align-items: center; gap: 8px; border: 0; background: var(--fill); border-radius: 10px;
  padding: 5px 10px 5px 5px; font: inherit; font-size: 14px; color: inherit; cursor: pointer;
}
.sw:focus-visible { outline: 3px solid var(--accent); }
.chk {
  width: 24px; height: 24px; border-radius: 6px; overflow: hidden; flex: none; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.15);
  background-color: #fff; background-image: conic-gradient(#d1d1d6 25%, #fff 0 50%, #d1d1d6 0 75%, #fff 0); background-size: 8px 8px;
}
.chk span { display: block; width: 100%; height: 100%; }
.txt { font-variant-numeric: tabular-nums; }
.muted { color: var(--muted); }
</style>
