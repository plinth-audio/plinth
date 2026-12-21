<script setup lang="ts">
// Builds the matching control from the description of a setting (schema from the stand).
// This way the settings of your own widgets appear automatically, without anyone writing Vue.
import type { ColorValue, GradientStop, Palette, SettingSchema, SettingValue } from '~/types'

// secretSet: for secret text fields (token) something is already saved – the value itself never comes back
// palette/dynamic: for colour fields (colours from the palette or from the cover)
const props = defineProps<{ setting: SettingSchema, value: SettingValue | undefined, secretSet?: boolean, palette?: Palette | null, dynamic?: boolean }>()
const emit = defineEmits<{ change: [value: SettingValue] }>()

const id = useId()
const current = computed(() => props.value ?? props.setting.default)

// slider: show right away while dragging, send at most every 150 ms, send for sure when released
const local = ref<number | null>(null)
let timer: ReturnType<typeof setTimeout> | null = null
function onInput(e: Event) {
  local.value = Number((e.target as HTMLInputElement).value)
  if (!timer) {
    timer = setTimeout(() => {
      timer = null
      if (local.value !== null) emit('change', local.value)
    }, 150)
  }
}
function onChange() {
  if (timer) clearTimeout(timer)
  timer = null
  if (local.value !== null) emit('change', local.value)
  local.value = null
}
const shown = computed(() => local.value ?? (current.value as number))
</script>

<template>
  <div class="row field" :class="{ wide: setting.type === 'gradient' }">
    <label class="label" :for="id">
      {{ setting.label }}
      <span v-if="setting.help" class="help">{{ setting.help }}</span>
    </label>

    <ColorField
      v-if="setting.type === 'color'"
      :value="current as ColorValue"
      :palette="palette"
      :dynamic="dynamic"
      :label="setting.label"
      @change="emit('change', $event)"
    />

    <GradientBar
      v-else-if="setting.type === 'gradient'"
      :value="current as GradientStop[]"
      :palette="palette"
      :dynamic="dynamic"
      @change="emit('change', $event)"
    />

    <AppSwitch
      v-else-if="setting.type === 'bool'"
      :id="id"
      :label="setting.label"
      :model-value="current as boolean"
      @update:model-value="emit('change', $event)"
    />

    <div v-else-if="setting.type === 'range'" class="range">
      <input
        :id="id"
        type="range"
        :min="setting.min ?? 0"
        :max="setting.max ?? 100"
        :step="setting.step ?? 1"
        :value="shown"
        @input="onInput"
        @change="onChange"
      >
      <output :for="id">{{ shown }}<small v-if="setting.unit">&nbsp;{{ setting.unit }}</small></output>
    </div>

    <div v-else-if="setting.type === 'choice' && setting.options.length <= 4" class="segmented" role="radiogroup" :aria-label="setting.label">
      <button
        v-for="o in setting.options"
        :key="o.value"
        type="button"
        role="radio"
        :aria-checked="current === o.value"
        @click="emit('change', o.value)"
      >
        {{ o.label }}
      </button>
    </div>

    <input
      v-else-if="setting.type === 'text'"
      :id="id"
      class="text"
      :type="setting.secret ? 'password' : 'text'"
      :value="setting.secret ? '' : current"
      :placeholder="setting.secret && secretSet ? `•••••• ${tr('saved')}` : ''"
      :maxlength="setting.max ?? 500"
      autocomplete="off"
      spellcheck="false"
      @change="emit('change', ($event.target as HTMLInputElement).value)"
    >

    <select v-else-if="setting.type === 'choice'" :id="id" :value="current" @change="emit('change', ($event.target as HTMLSelectElement).value)">
      <option v-for="o in setting.options" :key="o.value" :value="o.value">
        {{ o.label }}
      </option>
    </select>
  </div>
</template>

<style scoped>
.field { flex-wrap: wrap; }
.field > .label { flex: 1 1 140px; }
.field.wide > .label { flex-basis: 100%; } /* narrow columns (editor): the slider moves below the label */
.range { display: flex; align-items: center; gap: 12px; flex: 1 1 260px; }
.range input { flex: 1; accent-color: var(--accent); min-width: 120px; }
output { min-width: 64px; text-align: right; font-variant-numeric: tabular-nums; }
output small { color: var(--muted); }

.segmented {
  display: inline-flex; flex-wrap: wrap; background: var(--fill); border-radius: 10px; padding: 2px; gap: 2px;
}
.segmented button {
  border: 0; background: transparent; padding: 6px 12px; border-radius: 8px; cursor: pointer; font-size: 14px;
}
.segmented button[aria-checked="true"] { background: var(--card); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15); }
.segmented button:focus-visible { outline: 3px solid var(--accent); }

.text {
  font: inherit; color: inherit; background: var(--fill); border: 0; border-radius: 10px; padding: 8px 10px;
  flex: 1 1 260px; min-width: 0;
}
.text:focus-visible { outline: 3px solid var(--accent); }

select {
  font: inherit; color: inherit; background: var(--fill); border: 0; border-radius: 10px; padding: 6px 10px;
}
</style>
