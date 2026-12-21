<script setup lang="ts">
// "Access" section: change the password, log out.
const { auth, changePassword, logout } = useStand()

const open = ref(false)
const old = ref('')
const pw = ref('')
const pw2 = ref('')
const busy = ref(false)
const message = ref<{ text: string, ok: boolean } | null>(null)

const problem = computed(() => {
  if (!old.value) return ''
  if (pw.value.length < 8) return tr('At least 8 characters')
  if (pw.value !== pw2.value) return pw2.value ? tr('The new passwords do not match') : ''
  return null
})

async function submit() {
  if (problem.value !== null || busy.value) return
  busy.value = true
  message.value = null
  try {
    await changePassword(old.value, pw.value)
    message.value = { text: tr('Password changed. Other devices have to log in again.'), ok: true }
    old.value = pw.value = pw2.value = ''
    open.value = false
  }
  catch (e: any) {
    message.value = { text: e.message, ok: false }
  }
  finally {
    busy.value = false
  }
}
</script>

<template>
  <section v-if="auth?.protected" class="card">
    <div class="row">
      <span class="label">{{ tr('Password') }}</span>
      <button class="btn" type="button" :aria-expanded="open" @click="open = !open">
        {{ open ? tr('Cancel') : tr('Change') }}
      </button>
    </div>
    <form v-if="open" class="row change" @submit.prevent="submit">
      <input class="visually-hidden" type="text" name="username" value="plinth" autocomplete="username" tabindex="-1" aria-hidden="true" readonly>
      <PasswordField v-model="old" :label="tr('Current password')" autocomplete="current-password" />
      <PasswordField v-model="pw" :label="tr('New password')" autocomplete="new-password" />
      <PasswordField v-model="pw2" :label="tr('Repeat new password')" autocomplete="new-password" />
      <p v-if="problem" class="hint">
        {{ problem }}
      </p>
      <button class="btn primary" type="submit" :disabled="problem !== null || busy">
        {{ busy ? tr('One moment …') : tr('Change password') }}
      </button>
    </form>
    <p v-if="message" class="row msg" :class="{ bad: !message.ok }" role="status">
      {{ message.text }}
    </p>
    <div class="row">
      <span class="label">{{ tr('On this device') }}</span>
      <button class="btn" type="button" @click="logout()">
        {{ tr('Log out') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.change { display: grid; gap: 12px; }
.hint { margin: 0; font-size: 13px; color: var(--danger); }
.msg { margin: 0; font-size: 14px; color: var(--ok); }
.msg.bad { color: var(--danger); }
.btn:disabled { opacity: 0.45; cursor: default; }
.change .btn { justify-self: start; }
</style>
