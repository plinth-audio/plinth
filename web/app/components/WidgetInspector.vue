<script setup lang="ts">
// Settings of the selected widget: size (also without dragging), colour, its own values.
// Changes go to the editor as a new layout (it saves and remembers the step for undo).
import type { Effect, Palette, SettingSchema, SettingValue, Widget } from '~/types'
import { clampBox, problem } from '~/utils/layout'

const props = defineProps<{
  widget: Widget
  effect?: Effect
  palettes: Palette[]
  slotPalette: string
  others: Widget[]
  effects: Record<string, Effect>
}>()
const emit = defineEmits<{
  change: [w: Widget, coalesce?: string]
  duplicate: []
  remove: []
  close: []
  problem: [msg: string]
  preview: []
}>()

const cur = computed(() => props.widget)

function apply(changes: Partial<Widget>, coalesce?: string) {
  const w = { ...props.widget, ...changes }
  const msg = problem([...props.others, w], props.effects)
  if (msg) {
    emit('problem', msg)
    return
  }
  emit('change', w, coalesce)
}

function resize(dw: number, dh: number) {
  const e = props.effect
  const b = cur.value
  let w = b.w + dw
  let h = b.h + dh
  if (e?.aspect) { // cover: width and height together
    const s = dw || Math.round(dh * e.aspect)
    w = b.w + s
    h = Math.round(w / e.aspect)
  }
  const min = e?.min_size ?? [1, 1]
  if (w < min[0] || h < min[1]) return emit('problem', tr('"{name}" needs at least {w} × {h} cells', { name: e?.name ?? '', w: min[0], h: min[1] }))
  const next = clampBox({ ...b, w, h }, [w, h])
  apply({ x: next.x, y: next.y, w: next.w, h: next.h })
}

// layer: opacity and blending with what lies below
const opacitySetting = computed<SettingSchema>(() => ({
  key: 'opacity', label: tr('Opacity'), type: 'range', default: 100, min: 0, max: 100, step: 5, unit: '%', options: [], help: '',
}))
const blends = [
  { id: 'normal', name: 'Normal' },
  { id: 'lighten', name: 'Lighten' },
] as const

// only show fields whose condition matches (e.g. "Colour" only when Fill = colour)
const shownSchema = computed(() => (props.effect?.settings_schema ?? []).filter(s =>
  !s.visible_if || Object.entries(s.visible_if).every(([k, v]) => {
    const cur = props.widget.settings[k] ?? props.effect?.settings_schema.find(x => x.key === k)?.default
    return Array.isArray(v) ? (v as unknown[]).includes(cur) : cur === v      // list = one of these values
  })))

// palette of the widget – for "From the cover" the colours of the recognized song (if there is one)
const { status } = useStand()
const widgetPalette = computed(() => {
  const p = props.palettes.find(x => x.id === (props.widget.palette ?? props.slotPalette))
  return p?.dynamic ? (status.value.recognition?.track?.colors ?? p) : p
})
const dynamic = computed(() => !!props.palettes.find(x => x.id === (props.widget.palette ?? props.slotPalette))?.dynamic)

function setSetting(key: string, value: SettingValue) {
  apply({ settings: { ...props.widget.settings, [key]: value } }, `${props.widget.id}:${key}`)
}

</script>

<template>
  <div class="inspector">
    <div class="head">
      <span class="icon"><WidgetIcon :type="widget.type" /></span>
      <div class="titles">
        <strong>{{ effect?.name ?? widget.type }}</strong>
        <span class="muted">{{ tr('{w} × {h} cells', { w: cur.w, h: cur.h }) }}<template v-if="effect?.floating"> · {{ tr('floats above others') }}</template><template v-if="widget.hidden"> · {{ tr('hidden') }}</template></span>
      </div>
      <button type="button" class="icon-btn close" :aria-label="tr('Clear selection')" @click="emit('close')">
        ✕
      </button>
    </div>

    <p v-if="!effect" class="sec muted">
      {{ tr('This widget is not installed (plugin off or removed). It is skipped.') }}
    </p>

    <div class="sec">
      <span class="lab">{{ tr('Size') }}</span>
      <div class="steppers">
        <div class="stepper">
          <span>{{ tr('Width') }}</span>
          <span class="val">{{ cur.w }}</span>
          <div class="pair">
            <button type="button" :aria-label="tr('narrower')" @click="resize(-1, 0)">
              −
            </button>
            <button type="button" :aria-label="tr('wider')" @click="resize(1, 0)">
              +
            </button>
          </div>
        </div>
        <div class="stepper">
          <span>{{ tr('Height') }}</span>
          <span class="val">{{ cur.h }}</span>
          <div class="pair">
            <button type="button" :aria-label="tr('lower')" @click="resize(0, -1)">
              −
            </button>
            <button type="button" :aria-label="tr('taller')" @click="resize(0, 1)">
              +
            </button>
          </div>
        </div>
      </div>
    </div>

    <div v-if="effect?.uses_palette !== false" class="sec">
      <span class="lab">{{ tr('Colour') }}</span>
      <div class="swatches" role="radiogroup" :aria-label="tr('Colour')">
        <button type="button" role="radio" class="swatch" :aria-checked="widget.palette === null" @click="apply({ palette: null })">
          <PaletteChip :palette="palettes.find(p => p.id === slotPalette)" :size="22" />
          {{ tr('Like the view') }}
        </button>
        <button
          v-for="p in palettes"
          :key="p.id"
          type="button"
          role="radio"
          class="swatch"
          :aria-checked="widget.palette === p.id"
          @click="apply({ palette: p.id })"
        >
          <PaletteChip :palette="p" :size="22" />
          {{ p.name }}
        </button>
      </div>
    </div>

    <div class="sec">
      <span class="lab">{{ tr('Layer') }}</span>
      <SettingField
        :setting="opacitySetting"
        :value="widget.opacity ?? 100"
        @change="apply({ opacity: Number($event) }, `${widget.id}:opacity`)"
      />
      <div class="blend-row">
        <span>{{ tr('Blending') }}</span>
        <div class="segmented" role="radiogroup" :aria-label="tr('Blending')">
          <button
            v-for="b in blends"
            :key="b.id"
            type="button"
            role="radio"
            :aria-checked="(widget.blend ?? 'normal') === b.id"
            @click="apply({ blend: b.id })"
          >
            {{ tr(b.name) }}
          </button>
        </div>
      </div>
      <p class="muted small">
        {{ tr('"Lighten" only lets bright parts show through – good for sound widgets on top of pictures.') }}
      </p>
      <div class="switch-row">
        <span>{{ tr('Hide') }}</span>
        <AppSwitch :label="tr('Hide')" :model-value="!!widget.hidden" @update:model-value="apply({ hidden: $event })" />
      </div>
    </div>

    <div v-if="effect?.floating" class="try">
      <button type="button" class="btn" @click="emit('preview')">
        {{ tr('Show on the display now') }}
      </button>
      <span class="muted small">{{ tr('With the recognized song, otherwise with an example.') }}</span>
    </div>

    <div v-if="shownSchema.length" class="values">
      <SettingField
        v-for="s in shownSchema"
        :key="s.key"
        :setting="s"
        :value="widget.settings[s.key]"
        :palette="widgetPalette"
        :dynamic="dynamic"
        @change="setSetting(s.key, $event)"
      />
    </div>

    <div class="actions">
      <button v-if="effect" type="button" class="btn" @click="emit('duplicate')">
        {{ tr('Duplicate') }}
      </button>
      <button type="button" class="btn danger" @click="emit('remove')">
        {{ tr('Remove') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.inspector { display: flex; flex-direction: column; }
.try { display: flex; flex-direction: column; gap: 6px; padding: 12px 18px; border-top: 1px solid var(--line); }
.try .btn { align-self: flex-start; }
.head { display: flex; align-items: center; gap: 12px; padding: 18px 18px 14px; }
.icon { width: 44px; height: 44px; border-radius: 12px; background: var(--fill); display: grid; place-items: center; flex: none; }
.titles { display: flex; flex-direction: column; flex: 1; min-width: 0; }
.titles strong { font-size: 20px; letter-spacing: -0.01em; }
.titles .muted { font-size: 13px; }
.close { font-size: 15px; }

.sec { display: flex; flex-direction: column; gap: 8px; padding: 14px 18px; border-top: 1px solid var(--line); }
.lab { font-weight: 500; }
.switch-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.switch-row p { margin: 2px 0 0; }
.help { font-size: 13px; color: var(--muted); line-height: 18px; }


.steppers { display: flex; flex-direction: column; gap: 8px; }
.stepper { display: flex; align-items: center; gap: 10px; }
.stepper > span:first-child { flex: 1; }
.val { min-width: 28px; text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }
.pair { display: flex; background: var(--fill); border-radius: 9px; overflow: hidden; }
.pair button { border: 0; background: transparent; width: 44px; height: 32px; font-size: 18px; cursor: pointer; }
.pair button + button { border-left: 1px solid var(--line); }
.pair button:hover { background: color-mix(in srgb, var(--text) 8%, transparent); }
.pair button:focus-visible { outline: 3px solid var(--accent); outline-offset: -3px; }

.swatches { display: flex; flex-wrap: wrap; gap: 6px; }
.swatch {
  display: inline-flex; align-items: center; gap: 6px; border: 2px solid transparent; background: var(--fill);
  border-radius: 999px; padding: 3px 10px 3px 3px; cursor: pointer; font-size: 13px;
}
.swatch[aria-checked="true"] { border-color: var(--accent); background: var(--card); }
.swatch:focus-visible { outline: 3px solid var(--accent); }

.values { border-top: 1px solid var(--line); }
.values :deep(.row + .row) { border-top: 1px solid var(--line); }
.values :deep(.row) { padding-left: 18px; padding-right: 18px; }

.actions { display: flex; gap: 8px; padding: 16px 18px 18px; border-top: 1px solid var(--line); margin-top: auto; }
.actions .btn { flex: 1; }
.btn.danger { color: var(--danger); background: color-mix(in srgb, var(--danger) 12%, var(--card)); }
.blend-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 8px 0 4px; }
.segmented { display: inline-flex; background: var(--fill); border-radius: 10px; padding: 2px; gap: 2px; }
.segmented button { border: 0; background: transparent; padding: 5px 12px; border-radius: 8px; cursor: pointer; font: inherit; font-size: 14px; color: inherit; }
.segmented button[aria-checked="true"] { background: var(--card); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15); font-weight: 600; }
</style>
