<script setup lang="ts">
// "Software" section: version, look for updates, install, go back to the previous version.
const { info, failure, busy, load, poll, check, install, rollback, setSetting, dismiss } = useUpdate()

onMounted(async () => {
  await load()
  if (busy.value) poll()
})

const job = computed(() => info.value?.job)
const avail = computed(() => info.value?.available ?? null)
const result = computed(() => info.value?.last_result ?? null)

const checkedText = computed(() => {
  const t = info.value?.checked_at
  if (!t) return tr('Not checked yet')
  const min = Math.round((Date.now() / 1000 - t) / 60)
  if (min < 1) return tr('Checked just now')
  if (min < 60) return tr('Last checked {n} min ago', { n: min })
  return tr('Last checked at {time}', { time: new Date(t * 1000).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }) })
})
const justChecked = ref(false)
async function doCheck() {
  justChecked.value = true
  await check()
}

// release notes (GitHub Markdown): plain text with clickable links and **bold**, no HTML from outside
type NotePart = { text: string, href?: string, bold?: boolean }
function noteParts(md: string): NotePart[] {
  const parts: NotePart[] = []
  const rx = /\[([^\]]+)\]\((https:\/\/[^\s)]+)\)|(https:\/\/[^\s)<>]+)|\*\*([^*]+)\*\*/g
  let pos = 0
  for (const m of md.matchAll(rx)) {
    if (m.index! > pos) parts.push({ text: md.slice(pos, m.index) })
    if (m[1]) parts.push({ text: m[1], href: m[2] })
    else if (m[3]) parts.push({ text: m[3], href: m[3] })
    else parts.push({ text: m[4]!, bold: true })
    pos = m.index! + m[0].length
  }
  if (pos < md.length) parts.push({ text: md.slice(pos) })
  return parts
}

const size = (b: number) => b ? `${(b / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 })} MB` : ''
const date = (s: string | null) => s ? new Date(s).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' }) : ''

// switch back: click twice (8 s time)
const confirmBack = ref(false)
let backTimer: ReturnType<typeof setTimeout> | undefined
function back() {
  if (!confirmBack.value) {
    confirmBack.value = true
    clearTimeout(backTimer)
    backTimer = setTimeout(() => (confirmBack.value = false), 8000)
    return
  }
  confirmBack.value = false
  rollback()
}

const stepText = computed(() => {
  if (info.value?.pending && job.value?.state === 'idle')
    return tr('Version {v} is running on trial. It will be clear in a moment whether everything works …', { v: info.value.pending.to })
  switch (job.value?.state) {
    case 'checking': return tr('Looking for updates …')
    case 'downloading': return job.value.message || tr('Downloading …')
    case 'installing': return job.value.message || tr('Installing …')
    case 'restarting': return `${job.value.message || tr('Restarting …')} ${tr('The display goes dark briefly, this page reloads by itself afterwards.')}`
    default: return ''
  }
})
</script>

<template>
  <section v-if="info" id="software" class="card">
    <!-- result of the last update -->
    <div v-if="result" class="row result" :class="result.ok ? 'ok' : 'bad'" role="status">
      <div class="label">
        <template v-if="result.ok && result.rollback">
          <strong>{{ tr('Back on version {v}', { v: result.to }) }}</strong>
        </template>
        <template v-else-if="result.ok">
          <strong>{{ tr('Updated to version {v}', { v: result.to }) }}</strong>
        </template>
        <template v-else>
          <strong>{{ tr('Version {v} did not start', { v: result.to }) }}</strong>
          <span class="help">{{ tr('The stand runs version {v} again. Reason: {reason}.', { v: result.from, reason: result.reason }) }}</span>
        </template>
      </div>
      <button class="btn" type="button" @click="dismiss()">
        OK
      </button>
    </div>

    <div class="row">
      <div class="label">
        <span>{{ tr('Version {v}', { v: info.version }) }}</span>
        <span class="help">{{ info.installed ? checkedText : tr('Development folder – updates only exist on the stand') }}</span>
      </div>
      <button v-if="info.installed" class="btn" type="button" :disabled="busy" @click="doCheck()">
        {{ job?.state === 'checking' ? tr('Searching …') : tr('Look for updates') }}
      </button>
    </div>

    <!-- available update -->
    <div v-if="avail && job?.state !== 'restarting'" class="row update">
      <div class="label">
        <strong>{{ tr('Version {v} is here', { v: avail.version }) }}</strong>
        <span v-if="avail.prerelease" class="tag">Beta</span>
        <span class="help">{{ [date(avail.published), size(avail.size)].filter(Boolean).join(' · ') }}</span>
        <details v-if="avail.notes" class="notes">
          <summary>{{ tr('What’s new?') }}</summary>
          <p><template v-for="(part, i) in noteParts(avail.notes)" :key="i"><a v-if="part.href" :href="part.href" target="_blank" rel="noopener noreferrer">{{ part.text }}</a><strong v-else-if="part.bold">{{ part.text }}</strong><template v-else>{{ part.text }}</template></template></p>
        </details>
        <span v-if="avail.failed_before" class="help warn">{{ tr('This version did not start on the last attempt.') }}</span>
        <span class="help">{{ tr('The display restarts briefly. If something does not work, the stand goes back to version {v} by itself.', { v: info.version }) }}</span>
      </div>
      <button class="btn primary" type="button" :disabled="busy" @click="install(avail.version)">
        {{ avail.failed_before ? tr('Try again') : tr('Update now') }}
      </button>
    </div>
    <div v-else-if="info.installed && justChecked && !busy && info.checked_at && !job?.message" class="row">
      <span class="label muted">{{ tr('You have the latest version.') }}</span>
    </div>

    <!-- progress -->
    <div v-if="busy && job?.state !== 'checking' && stepText" class="row progress" role="status" aria-live="polite">
      <div class="label">
        <span>{{ stepText }}</span>
        <div v-if="job?.state === 'downloading'" class="bar" :aria-valuenow="Math.round((job.progress ?? 0) * 100)" role="progressbar" aria-valuemin="0" aria-valuemax="100">
          <span :style="{ width: `${(job.progress ?? 0) * 100}%` }" />
        </div>
      </div>
    </div>

    <p v-if="job?.state === 'error' || failure" class="row error" role="alert">
      {{ failure || job?.message }}
    </p>

    <template v-if="info.installed">
      <div class="row">
        <div class="label">
          <span>{{ tr('Look for updates automatically') }}</span>
          <span class="help">{{ tr('Once a day. Nothing is installed until you confirm it here.') }}</span>
        </div>
        <AppSwitch :label="tr('Look for updates automatically')" :model-value="info.settings.auto_check" @update:model-value="setSetting('auto_check', $event)" />
      </div>
      <div class="row">
        <div class="label">
          <span>{{ tr('Beta versions') }}</span>
          <span class="help">{{ tr('Try new things earlier. May contain bugs.') }}</span>
        </div>
        <AppSwitch :label="tr('Offer beta versions')" :model-value="info.settings.beta" @update:model-value="setSetting('beta', $event)" />
      </div>
      <div v-if="info.previous" class="row">
        <div class="label">
          <span>{{ tr('Previous version {v}', { v: info.previous }) }}</span>
          <span class="help">{{ tr('In case something is wrong with the new one.') }}</span>
        </div>
        <button class="btn" :class="{ danger: confirmBack }" type="button" :disabled="busy" @click="back()">
          {{ confirmBack ? tr('Really go back?') : tr('Switch back') }}
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.btn:disabled { opacity: 0.45; cursor: default; }
.btn.danger { background: var(--danger); color: #fff; }
.result.ok { background: color-mix(in srgb, var(--ok) 14%, var(--card)); }
.result.bad { background: color-mix(in srgb, var(--danger) 14%, var(--card)); }
.update { align-items: flex-start; }
.update .label { display: grid; gap: 4px; }
.tag {
  justify-self: start; font-size: 12px; font-weight: 600; padding: 1px 8px; border-radius: 999px;
  background: color-mix(in srgb, var(--accent) 18%, var(--card)); color: var(--accent);
}
.notes summary { cursor: pointer; color: var(--accent); font-size: 14px; }
.notes a { color: var(--accent); overflow-wrap: anywhere; }
.notes p { white-space: pre-wrap; font-size: 14px; margin: 6px 0 0; max-height: 240px; overflow: auto; }
.bar { height: 6px; border-radius: 3px; background: var(--fill); margin-top: 8px; overflow: hidden; }
.bar span { display: block; height: 100%; background: var(--accent); transition: width 0.3s; }
.warn { color: var(--danger); }
.error { margin: 0; color: var(--danger); font-size: 14px; }
</style>
