<script setup lang="ts">
// "Music recognition" section: off until you deliberately choose a service. Services that send audio out of the
// house need an explicit confirmation (with a note on what goes where).
import type { RecognitionInfo, RecognitionService, SettingValue } from '~/types'

const { status } = useStand()
const info = ref<RecognitionInfo | null>(null)
const failure = ref<string | null>(null)

async function load() {
  try {
    info.value = await $fetch<RecognitionInfo>('/api/recognition')
  }
  catch {
    failure.value = tr('Music recognition could not be loaded.')
  }
}
onMounted(load)
// plugins changed → fetch the list of services again. The display only picks up new services on the next frame,
// so wait a moment.
let reloadTimer: ReturnType<typeof setTimeout> | undefined
watch(useState('pluginsChanged', () => 0), () => {
  clearTimeout(reloadTimer)
  reloadTimer = setTimeout(load, 800)
})
onBeforeUnmount(() => clearTimeout(reloadTimer))

async function patch(body: Record<string, unknown>) {
  try {
    info.value = await $fetch<RecognitionInfo>('/api/recognition', { method: 'PATCH', body })
    failure.value = null
    return true
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('That did not work.')
    return false
  }
}

const live = computed(() => status.value.recognition)
const active = computed(() => info.value?.services.find(s => s.id === info.value?.service) ?? null)
const slower = computed(() => !!active.value && Number(info.value?.interval) < active.value.min_interval)
// "Off" as the first entry; while a confirmation is open, the requested service is marked
const choices = computed(() => [
  { id: 'off', name: tr('Off'), description: tr('Nothing is recognized.'), tag: '' },
  ...(info.value?.services ?? []).map(s => ({
    ...s,
    tag: s.sends_audio ? tr('Internet') : (s.builtin ? '' : tr('Plugin')),
  })),
])
const current = computed(() => asking.value?.id ?? info.value?.service)
const external = computed(() => (info.value?.services ?? []).filter(s => !s.builtin))

// switching on: services that send audio only after confirmation
const asking = ref<RecognitionService | null>(null)
function choose(s: RecognitionService | null) {
  if (!s) {
    asking.value = null
    patch({ service: 'off' })
    return
  }
  if (s.id === info.value?.service) return
  if (s.sends_audio) {
    asking.value = s
    return
  }
  asking.value = null
  patch({ service: s.id })
}
async function confirm() {
  if (asking.value && await patch({ service: asking.value.id })) asking.value = null
}

function setValue(key: string, value: SettingValue) {
  patch({ for: active.value!.id, settings: { [key]: value } })
}

async function now() {
  try {
    await $fetch('/api/recognition/now', { method: 'POST' })
  }
  catch {}
}

const stateText = computed(() => {
  const r = live.value
  if (!r || !info.value || info.value.service === 'off') return ''
  switch (r.state) {
    case 'mic_off': return tr('The microphone is off – nothing is recognized.')
    case 'waiting': return r.track ? tr('Listens now and then whether a new song is playing.') : tr('Waiting for music.')
    case 'searching': return tr('Recognizing …')
    case 'speech': return tr('People are talking – recognition waits for music and sends nothing until then.')
    case 'found': return tr('Recognized.')
    case 'no_match': return tr('This song was not recognized.')
    case 'error': return r.message || tr('The service reports an error.')
    default: return ''
  }
})
</script>

<template>
  <section id="recognition" class="card">
    <template v-if="info">
      <div v-if="info.service === 'off' && !asking" class="row intro">
        <div class="label">
          <span>{{ tr('The stand can recognize which song is playing and show its title, artist and cover.') }}</span>
          <span class="help">
            {{ tr('Everything else works just the same without recognition. It stays off until you choose a service here.') }}
          </span>
        </div>
      </div>

      <!-- choose a service: list one below the other, like the views -->
      <div role="radiogroup" :aria-label="tr('Recognition service')" class="group">
        <button
          v-for="s in choices"
          :key="s.id"
          type="button"
          role="radio"
          class="row svc"
          :aria-checked="current === s.id"
          @click="choose(s.id === 'off' ? null : s)"
        >
          <span class="radio" aria-hidden="true" />
          <span class="label">
            <span class="name">
              {{ s.name }}
              <span v-if="s.tag" class="tag">{{ s.tag }}</span>
            </span>
            <span class="help">{{ s.description }}</span>
          </span>
        </button>
      </div>
      <p v-if="!external.length" class="row muted hint">
        {{ tr('Real recognition (e.g. ShazamIO) is available under "Plugins → Catalog".') }}
      </p>
      <p v-if="info.service_missing" class="row warn" role="alert">
        {{ tr('The chosen recognition service is no longer installed or is switched off.') }}
      </p>

      <!-- confirmation for services that send audio -->
      <div v-if="asking" class="row ask" role="alertdialog" aria-labelledby="ask-title">
        <div class="label">
          <strong id="ask-title">{{ tr('Switch on {name}?', { name: asking.name }) }}</strong>
          <span class="help">
            {{ tr('While music is playing, a short recording (about {n} seconds) or a fingerprint calculated from it is sent over the internet for recognition now and then – never during silence and never when the microphone is off.', { n: Math.round(asking.snippet_seconds) }) }}
          </span>
          <span v-if="asking.privacy" class="help">{{ asking.privacy }}</span>
        </div>
        <div class="actions">
          <button type="button" class="btn" @click="asking = null">
            {{ tr('Cancel') }}
          </button>
          <button type="button" class="btn primary" @click="confirm()">
            {{ tr('Switch on') }}
          </button>
        </div>
      </div>

      <!-- settings of the chosen service -->
      <template v-if="active && !asking">
        <SettingField
          v-for="s in active.settings_schema"
          :key="s.key"
          :setting="s"
          :value="active.settings[s.key]"
          :secret-set="active.secrets_set.includes(s.key)"
          @change="setValue(s.key, $event)"
        />
        <div class="row">
          <label class="label" for="rec-interval">
            {{ tr('Check whether a new song is playing') }}
            <span class="help">{{ tr('After a pause between two songs it recognizes again right away. Otherwise this often, in case the sound does not give away a change.') }}</span>
          </label>
          <select id="rec-interval" :value="info.interval" @change="patch({ interval: ($event.target as HTMLSelectElement).value })">
            <option v-for="o in info.intervals" :key="o.value" :value="o.value">
              {{ tr('every {time}', { time: o.label }) }}
            </option>
          </select>
        </div>
        <p v-if="slower" class="row muted hint">
          {{ tr('{name} asks at most every {n} seconds, so that the service does not block it.', { name: active.name, n: Math.round(active.min_interval) }) }}
        </p>
        <div class="row">
          <div class="label">
            {{ tr('Detect song changes without a pause') }}
            <span class="help">{{ tr('Notices from the sound when a new song follows right away (live albums, mixes) and then asks right away.') }}</span>
          </div>
          <AppSwitch
            :label="tr('Detect song changes without a pause')"
            :model-value="info.detect_changes"
            @update:model-value="patch({ detect_changes: $event })"
          />
        </div>
        <div class="row" role="status" aria-live="polite">
          <span class="label" :class="{ warn: live?.state === 'error' }">{{ stateText }}</span>
          <button type="button" class="btn" :disabled="live?.state === 'searching' || live?.state === 'mic_off'" @click="now()">
            {{ tr('Recognize now') }}
          </button>
        </div>
      </template>

      <p v-if="failure" class="row warn" role="alert">
        {{ failure }}
      </p>
    </template>
  </section>
</template>

<style scoped>
.svc {
  width: 100%; gap: 14px; align-items: center; text-align: left; cursor: pointer;
  background: none; border: 0; font: inherit; color: inherit;
}
.svc + .svc, .intro + .group, .group + * { border-top: 1px solid var(--line); }
.svc .label { display: grid; gap: 2px; }
.svc .name { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; }
.svc:focus-visible { outline: 3px solid var(--accent); outline-offset: -3px; border-radius: 12px; }
.radio {
  flex: none; width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--muted);
  transition: border-width 0.15s, border-color 0.15s;
}
.svc[aria-checked="true"] .radio { border: 7px solid var(--accent); }
.tag { font-size: 11px; font-weight: 500; padding: 1px 7px; border-radius: 999px; background: var(--fill); color: var(--muted); }
.hint { margin: 0; font-size: 13px; }
.warn { color: var(--danger); margin: 0; }
.ask { background: color-mix(in srgb, var(--accent) 10%, var(--card)); flex-wrap: wrap; gap: 12px; }
.ask .label { display: grid; gap: 6px; flex: 1 1 320px; }
.actions { display: flex; gap: 8px; }
.btn:disabled { opacity: 0.45; cursor: default; }
.segmented {
  display: inline-flex; flex-wrap: wrap; background: var(--fill); border-radius: 10px; padding: 2px; gap: 2px;
}
.segmented button {
  border: 0; background: transparent; padding: 6px 12px; border-radius: 8px; cursor: pointer; font-size: 14px; color: inherit;
}
.segmented button[aria-checked="true"] { background: var(--card); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15); }
select { font: inherit; color: inherit; background: var(--fill); border: 0; border-radius: 10px; padding: 6px 10px; }
</style>
