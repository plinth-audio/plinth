<script setup lang="ts">
import type { Palette } from '~/types'

defineProps<{ palette?: Palette, size?: number }>()
</script>

<template>
  <span
    class="chip"
    :style="{
      width: `${size ?? 14}px`,
      height: `${size ?? 14}px`,
      background: palette?.dynamic
        ? 'conic-gradient(#ff7a90, #ffc45c, #8be07a, #78dcff, #a68cff, #ff7a90)'
        : palette ? `linear-gradient(180deg, ${palette.top}, ${palette.bottom})` : 'var(--fill)',
    }"
    aria-hidden="true"
  />
</template>

<style scoped>
.chip { display: inline-block; flex: none; border-radius: 50%; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.15); }
</style>
