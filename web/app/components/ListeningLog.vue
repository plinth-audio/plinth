<script setup lang="ts">
// "Listening log" section: the recognized songs as a .scrobbler.log file (format of Rockbox players),
// to check and submit to Last.fm or an own server (app/plinth/listening.py)
interface LogInfo { listened: number, skipped: number, exported: number, first: number, until: number }

const { status } = useStand()
const spans = [
  { value: 'new', label: 'Since the last download' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: 'all', label: 'Everything' },
] as const
const span = ref<typeof spans[number]['value']>('new')
const streamed = ref(false)
const info = ref<LogInfo | null>(null)
const failure = ref<string | null>(null)
const busy = ref(false)

const query = computed(() => ({ span: span.value, streamed: streamed.value ? 1 : 0 }))
let seq = 0
async function load() {
  const my = ++seq
  try {
    const res = await $fetch<LogInfo>('/api/listening', { query: query.value })
    if (my === seq) info.value = res
  }
  catch {
    if (my === seq) failure.value = tr('The listening log could not be loaded.')
  }
}
onMounted(load)
watch(query, load)
watch(() => status.value.recognition?.track_version, load)

async function download() {
  if (!info.value) return
  busy.value = true
  failure.value = null
  try {
    const until = info.value.until
    const text = await $fetch<string>('/api/listening/log', { query: { ...query.value, until }, responseType: 'text' })
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `plinth-${new Date().toLocaleDateString('sv')}.scrobbler.log`      // sv: 2026-12-23
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
    await $fetch('/api/listening/exported', { method: 'POST', body: { until } })
    await load()
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('The download did not work.')
  }
  finally {
    busy.value = false
  }
}

const day = (t: number) => new Date(t * 1000).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' })
const summary = computed(() => {
  const i = info.value
  if (!i) return ''
  if (!i.listened && !i.skipped) return span.value === 'new' && i.exported ? tr('No new songs since the last download.') : tr('No songs yet.')
  const parts = [i.listened === 1 ? tr('1 song') : tr('{n} songs', { n: i.listened })]
  if (i.skipped) parts.push(tr('{n} played only briefly', { n: i.skipped }))
  parts.push(day(i.first) === day(i.until) ? day(i.first) : `${day(i.first)} – ${day(i.until)}`)
  return parts.join(' · ')
})
</script>

<template>
  <section id="log" class="card">
    <p class="row muted intro">
      {{ tr('The recognized songs as a file. You can check it on your computer and then submit it to Last.fm or your own server with a scrobbling tool. The stand itself sends nothing.') }}
    </p>
    <div class="row">
      <label class="label period" for="log-span">{{ tr('Period') }}</label>
      <select id="log-span" v-model="span">
        <option v-for="s in spans" :key="s.value" :value="s.value">
          {{ tr(s.label) }}
        </option>
      </select>
    </div>
    <div class="row">
      <div class="label">
        {{ tr('Include streamed songs') }}
        <span class="help">{{ tr('Songs whose title came from the speaker. Leave this off if your streaming service already scrobbles them, otherwise they count twice.') }}</span>
      </div>
      <AppSwitch v-model="streamed" :label="tr('Include streamed songs')" />
    </div>
    <div class="row">
      <span class="label" role="status" aria-live="polite">{{ summary }}</span>
      <button type="button" class="btn" :disabled="busy || !info || !(info.listened + info.skipped)" @click="download">
        {{ tr('Download') }}
      </button>
    </div>
    <p v-if="failure" class="row warn" role="alert">
      {{ failure }}
    </p>
  </section>
</template>

<style scoped>
.intro { margin: 0; font-size: 13px; }
.warn { color: var(--danger); margin: 0; }
.period { flex: 1 0 auto; }
select { min-width: 0; text-overflow: ellipsis; font: inherit; color: inherit; background: var(--fill); border: 0; border-radius: 10px; padding: 8px 12px; }
select:focus-visible { outline: 3px solid var(--accent); }
</style>
