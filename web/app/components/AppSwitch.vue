<script setup lang="ts">
defineProps<{ label: string }>()
const model = defineModel<boolean>({ required: true })
</script>

<template>
  <button
    type="button"
    role="switch"
    class="switch"
    :aria-checked="model"
    :aria-label="label"
    @click="model = !model"
  >
    <span class="knob" />
  </button>
</template>

<style scoped>
.switch {
  position: relative; flex: none; width: 51px; height: 31px; border: 0; border-radius: 999px;
  background: var(--fill); cursor: pointer; transition: background 0.2s; padding: 0;
}
.switch[aria-checked="true"] { background: var(--ok); }
.knob {
  position: absolute; top: 2px; left: 2px; width: 27px; height: 27px; border-radius: 50%;
  background: #fff; box-shadow: 0 2px 4px rgba(0, 0, 0, 0.25); transition: transform 0.2s;
}
.switch[aria-checked="true"] .knob { transform: translateX(20px); }
.switch:disabled { opacity: 0.4; cursor: default; }
.switch:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
</style>
