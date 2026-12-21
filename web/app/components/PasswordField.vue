<script setup lang="ts">
defineProps<{ label: string, autocomplete: 'new-password' | 'current-password' | 'off', autofocus?: boolean }>()
const model = defineModel<string>({ required: true })
const visible = ref(false)
const id = useId()
</script>

<template>
  <div class="pw">
    <label :for="id">{{ label }}</label>
    <div class="box">
      <input
        :id="id"
        v-model="model"
        :type="visible ? 'text' : 'password'"
        :autocomplete="autocomplete"
        :autofocus="autofocus"
        maxlength="200"
        spellcheck="false"
        autocapitalize="off"
      >
      <button type="button" class="eye" :aria-pressed="visible" :aria-label="visible ? tr('Hide password') : tr('Show password')" @click="visible = !visible">
        {{ visible ? tr('Hide') : tr('Show') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.pw { display: grid; gap: 6px; }
label { font-size: 14px; color: var(--muted); }
.box { display: flex; align-items: center; background: var(--fill); border-radius: 12px; }
input {
  flex: 1; min-width: 0; font: inherit; color: inherit; background: transparent; border: 0; padding: 12px 14px;
}
input:focus { outline: none; }
.box:focus-within { outline: 3px solid var(--accent); }
.eye { border: 0; background: none; color: var(--accent); cursor: pointer; padding: 8px 12px; font-size: 14px; }
</style>
