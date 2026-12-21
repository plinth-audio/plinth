<script setup lang="ts">
// First setup (choose a password) or login.
const props = defineProps<{ mode: 'setup' | 'login' }>()
const { setup, login } = useStand()

const pw = ref('')
const pw2 = ref('')
const busy = ref(false)
const message = ref<string | null>(null)
const MIN = 8

const problem = computed(() => {
  if (props.mode === 'login') return pw.value ? null : ''
  if (pw.value.length < MIN) return tr('At least {n} characters', { n: MIN })
  if (pw.value !== pw2.value) return pw2.value ? tr('The passwords do not match') : ''
  return null
})

async function submit() {
  if (problem.value !== null || busy.value) return
  busy.value = true
  message.value = null
  try {
    if (props.mode === 'setup') await setup(pw.value)
    else await login(pw.value)
  }
  catch (e: any) {
    message.value = e.message
    if (props.mode === 'login') pw.value = ''
  }
  finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="auth">
    <form class="card panel" @submit.prevent="submit">
      <!-- hidden user field, so that password managers file the entry correctly -->
      <input class="visually-hidden" type="text" name="username" value="plinth" autocomplete="username" tabindex="-1" aria-hidden="true" readonly>

      <template v-if="mode === 'setup'">
        <h1>{{ tr('Welcome') }}</h1>
        <p class="muted">
          {{ tr('Choose a password for your plinth. Only people who know it can change its settings on this page.') }}
        </p>
        <PasswordField v-model="pw" :label="tr('New password')" autocomplete="new-password" autofocus />
        <PasswordField v-model="pw2" :label="tr('Repeat password')" autocomplete="new-password" />
        <p class="hint" :class="{ bad: problem && pw2 }">
          {{ problem || tr('Looks good.') }}
        </p>
      </template>

      <template v-else>
        <h1>{{ tr('Log in') }}</h1>
        <PasswordField v-model="pw" :label="tr('Password')" autocomplete="current-password" autofocus />
      </template>

      <p v-if="message" class="error" role="alert">
        {{ message }}
      </p>

      <button class="btn primary big" type="submit" :disabled="problem !== null || busy">
        {{ busy ? tr('One moment …') : mode === 'setup' ? tr('Set password') : tr('Log in') }}
      </button>

      <details v-if="mode === 'login'" class="forgot">
        <summary>{{ tr('Forgot your password?') }}</summary>
        <ol>
          <li>{{ tr('Switch the stand off with the button (hold for about 4 seconds) and wait until the display is dark.') }}</li>
          <li>{{ tr('Take out the SD card and put it into a computer.') }}</li>
          <li>{{ tr('On the card ("bootfs") create an empty file named') }} <code>plinth-reset</code>.</li>
          <li>{{ tr('Put the card back and switch the stand on. This page then asks for a new password.') }}</li>
        </ol>
        <p class="muted">
          {{ tr('Your views and settings are kept.') }}
        </p>
      </details>

      <!-- first setup: the language the stand will use (taken from the browser, can be changed here) -->
      <select v-if="mode === 'setup'" class="lang" :value="lang" :aria-label="tr('Language')" @change="setLanguage(($event.target as HTMLSelectElement).value)">
        <option v-for="(n, code) in LANGUAGES" :key="code" :value="code">
          {{ n }}
        </option>
      </select>
    </form>
  </div>
</template>

<style scoped>
.auth { min-height: 100vh; display: grid; place-items: center; padding: 24px 16px; }
.panel { width: min(420px, 100%); padding: 28px 24px; display: grid; gap: 16px; }
h1 { margin: 0; }
p { margin: 0; }
.hint { font-size: 13px; color: var(--muted); min-height: 1.2em; }
.hint.bad { color: var(--danger); }
.error { color: var(--danger); font-size: 14px; }
.big { padding: 12px 16px; font-size: 17px; }
.btn:disabled { opacity: 0.45; cursor: default; }
.forgot { font-size: 14px; }
.lang { justify-self: center; font: inherit; font-size: 14px; color: var(--muted); background: transparent; border: 0; }
.forgot summary { cursor: pointer; color: var(--accent); }
.forgot ol { padding-left: 20px; display: grid; gap: 6px; }
code { background: var(--fill); padding: 1px 5px; border-radius: 5px; }
</style>
