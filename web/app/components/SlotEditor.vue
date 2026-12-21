<script setup lang="ts">
// Expanded view: name, colour, edit the layout (widgets and their values), duplicate and delete.
import type { Effect, Palette, Slot } from '~/types'

const props = defineProps<{ slot: Slot, effects: Record<string, Effect>, palettes: Palette[], canDelete: boolean }>()
const emit = defineEmits<{ duplicated: [uid: string], deleted: [], edit: [] }>()

const missing = computed(() => [...new Set(props.slot.layouts.flatMap(l => l.widgets).filter(w => !props.effects[w.type]).map(w => w.type))])
const { updateSlot, duplicateSlot, deleteSlot } = useStand()

const nameId = useId()
const name = ref(props.slot.name)
watch(() => props.slot.name, v => (name.value = v))
function saveName() {
  const v = name.value.trim()
  if (!v) name.value = props.slot.name
  else if (v !== props.slot.name) updateSlot(props.slot.uid, { name: v })
}

const confirming = ref(false)
async function onDuplicate() {
  const uid = await duplicateSlot(props.slot.uid)
  if (uid) emit('duplicated', uid)
}
async function onDelete() {
  if (!confirming.value) {
    confirming.value = true
    setTimeout(() => (confirming.value = false), 8000)
    return
  }
  await deleteSlot(props.slot.uid)
  emit('deleted')
}
</script>

<template>
  <div class="editor">
    <div class="row">
      <label class="label" :for="nameId">{{ tr('Name') }}</label>
      <input
        :id="nameId"
        v-model="name"
        class="name-input"
        maxlength="40"
        autocomplete="off"
        @blur="saveName"
        @keydown.enter="($event.target as HTMLInputElement).blur()"
      >
    </div>

    <div class="row colors">
      <span class="label">{{ tr('Colour') }}</span>
      <div class="swatches" role="radiogroup" :aria-label="tr('Colour')">
        <button
          v-for="p in palettes"
          :key="p.id"
          type="button"
          role="radio"
          class="swatch"
          :aria-checked="slot.palette === p.id"
          :title="p.name"
          @click="updateSlot(slot.uid, { palette: p.id })"
        >
          <PaletteChip :palette="p" :size="28" />
          <span class="swatch-name">{{ p.name }}</span>
        </button>
      </div>
    </div>

    <div class="row layout">
      <span class="label">
        {{ slot.layouts.length > 1 ? tr('Layouts') : tr('Layout') }}
        <span class="help">{{ slot.layouts.map(l => `${trName(l.name)}: ${l.widgets.map(w => effects[w.type]?.name ?? w.type).join(' + ')}`).join(' · ') }}</span>
      </span>
      <button type="button" class="btn primary" @click="emit('edit')">
        {{ slot.layouts.length > 1 ? tr('Edit layouts') : tr('Edit layout') }}
      </button>
    </div>
    <div v-if="missing.length" class="row muted">
      {{ tr('Not installed: {list}.', { list: missing.join(', ') }) }} {{ slot.available ? tr('These widgets are skipped.') : tr('The view is skipped.') }}
    </div>

    <div class="row actions">
      <span class="label" />
      <button v-if="slot.available" type="button" class="btn" @click="onDuplicate">
        {{ tr('Duplicate') }}
      </button>
      <button
        type="button"
        class="btn danger"
        :disabled="!canDelete"
        :title="canDelete ? '' : tr('The last view that is on cannot be deleted')"
        @click="onDelete"
      >
        {{ confirming ? tr('Really delete?') : tr('Delete') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.editor { background: color-mix(in srgb, var(--fill) 35%, var(--card)); border-top: 1px solid var(--line); }
.editor :deep(.row) { padding-left: 52px; }
.editor :deep(.row + .row) { border-top: 1px solid var(--line); }

.name-input {
  font: inherit; color: inherit; background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; padding: 6px 10px; width: min(260px, 55%);
}
.name-input:focus { outline: 3px solid var(--accent); outline-offset: 0; }

.colors { flex-wrap: wrap; }
.colors > .label { flex: 0 0 auto; min-width: 60px; }
.swatches { display: flex; flex-wrap: wrap; gap: 6px; }
.swatch {
  display: inline-flex; align-items: center; gap: 6px; border: 2px solid transparent; background: var(--card);
  border-radius: 999px; padding: 3px 10px 3px 3px; cursor: pointer; font-size: 13px;
}
.swatch[aria-checked="true"] { border-color: var(--accent); }
.swatch:focus-visible { outline: 3px solid var(--accent); }

.actions { gap: 8px; }
.btn.danger { color: var(--danger); }
.btn:disabled { opacity: 0.4; cursor: default; }
</style>
