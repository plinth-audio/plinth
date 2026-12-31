<script setup lang="ts">
const { state, status, preview, connected, error, auth, start, setGlobal, updateSlot, addSlot, setOrder, setCurrent, next } = useStand()
const editing = ref<string | null>(null) // uid of the view in the layout editor

const update = useUpdate()
// in the stand's setup hotspot (wifi.py): only the Wi-Fi setup page, nothing else
const portal = ref<any>(null)
onMounted(async () => {
  const p = await $fetch<any>('/api/wifi/portal').catch(() => null)
  if (p?.portal) {
    await setLanguage(p.setup_required ? browserLanguage() : (p.language ?? 'en'))
    portal.value = p
    return
  }
  await start()
  if (auth.value?.logged_in) update.load()
})
watch(() => auth.value?.logged_in, (on) => { if (on) update.load() })
const updateBanner = computed(() => {
  const i = update.info.value
  if (!i) return null
  if (i.last_result && !i.last_result.ok) return { text: tr('Update to {to} did not work – version {from} keeps running', { to: i.last_result.to, from: i.last_result.from }), bad: true }
  if (i.available && !i.available.failed_before && i.job.state === 'idle') return { text: tr('Version {v} is available', { v: i.available.version }), bad: false }
  return null
})

// null = not known yet, 'setup' / 'login' = access screen, 'app' = interface
const gate = computed(() => {
  if (!auth.value) return null
  if (auth.value.setup_required) return 'setup'
  if (!auth.value.logged_in) return 'login'
  return 'app'
})

const settings = computed(() => state.value?.settings)
const slots = computed(() => settings.value?.slots ?? [])
const effectsByType = computed(() => Object.fromEntries((state.value?.effects ?? []).map(e => [e.type, e])))
const palettesById = computed(() => Object.fromEntries((state.value?.palettes ?? []).map(p => [p.id, p])))

const shownSlot = computed(() => slots.value.find(s => s.uid === status.value.shown))
const levelText = computed(() => {
  if (status.value.mic === 'off') return tr('Microphone off (button on the left)')
  if (status.value.no_signal) return tr('No microphone signal')
  if (status.value.silent) return tr('Silence')
  return status.value.level_db != null ? `${status.value.level_db.toFixed(0)} dBFS` : ''
})
const usableCount = computed(() => slots.value.filter(s => s.enabled && s.available).length)

function canDisable(uid: string) {
  const s = slots.value.find(x => x.uid === uid)
  return !(s?.enabled && usableCount.value <= 1)
}
function canDelete(uid: string) {
  return slots.value.some(s => s.uid !== uid && s.enabled && s.available)
}

function move(uid: string, delta: number) {
  const order = slots.value.map(s => s.uid)
  const i = order.indexOf(uid)
  const j = i + delta
  if (j < 0 || j >= order.length) return
  ;[order[i], order[j]] = [order[j]!, order[i]!]
  setOrder(order)
}

// expanded view
function atMax(type: string) {
  const max = effectsByType.value[type]?.max_slots
  return max != null && slots.value.filter(s => s.layouts.some(l => l.widgets.some(w => w.type === type))).length >= max
}
const widgetNames = (s: { layouts: { widgets: { type: string }[] }[] }) =>
  [...new Set(s.layouts.flatMap(l => l.widgets).map(w => effectsByType.value[w.type]?.name ?? w.type))].join(', ')

const track = computed(() => status.value.recognition?.track ?? null)

const open = ref<string | null>(null)
const adding = ref(false)
// new view from a template or with one widget – then open the editor right away
async function add(what: { type: string } | { template: string }) {
  adding.value = false
  const uid = await addSlot(what)
  if (uid) {
    open.value = uid
    editing.value = uid
  }
}
const templates = computed(() => (state.value?.templates ?? []).filter(t => t.available))

// areas of the page – the address #area or #section (e.g. #software) selects the area
const TABS = [
  { id: 'display', name: 'Display', parts: ['display', 'views'] },
  { id: 'music', name: 'Music', parts: ['music', 'recognition', 'library', 'log', 'discogs'] },
  { id: 'devices', name: 'Devices', parts: ['devices', 'lights'] },
  { id: 'plugins', name: 'Plugins', parts: ['plugins', 'catalog'] },
  { id: 'system', name: 'System', parts: ['system', 'language', 'sound', 'software', 'access'] },
] as const
type TabId = typeof TABS[number]['id']
const tab = ref<TabId>('display')
function fromHash() {
  const h = decodeURIComponent(location.hash.slice(1))
  const t = TABS.find(x => (x.parts as readonly string[]).includes(h))
  if (!t) return
  tab.value = t.id
  // jump to the section within the area
  if (h !== t.id) {
    // sections load their data later – jump there once more afterwards
    nextTick(() => document.getElementById(h)?.scrollIntoView({ block: 'start' }))
    setTimeout(() => document.getElementById(h)?.scrollIntoView({ block: 'start' }), 600)
  }
  else window.scrollTo({ top: 0 })
}
function go(h: string) {
  history.replaceState(null, '', `#${h}`)
  fromHash()
}
function choose(id: TabId) {
  if (tab.value === id) { window.scrollTo({ top: 0, behavior: 'smooth' }); return }
  history.replaceState(null, '', `#${id}`)
  tab.value = id
  window.scrollTo({ top: 0 })
}
onMounted(() => { fromHash(); window.addEventListener('hashchange', fromHash) })
onBeforeUnmount(() => window.removeEventListener('hashchange', fromHash))
// dot on the tab when something is waiting there
const tabDot = computed<Record<string, boolean>>(() => ({
  system: !!updateBanner.value,
  plugins: !!state.value?.safe_mode,
}))

// the stand's language setting decides (the stand sends its labels already translated)
watch(() => settings.value?.globals.language as string | undefined, (l) => {
  if (l && l !== lang.value) setLanguage(l)
})
</script>

<template>
  <WifiSetup v-if="portal" :info="portal" />
  <AuthScreen v-else-if="gate === 'setup' || gate === 'login'" :key="gate" :mode="gate" />
  <p v-else-if="!gate && error" class="error lone" role="alert">
    {{ error }}
  </p>
  <main v-else-if="gate === 'app'" class="page">
    <header class="head">
      <h1><span class="logo" role="img" aria-label="plinth" /></h1>
      <span class="conn" :class="{ on: connected }">
        <span class="dot" />{{ connected ? tr('Connected') : tr('Connecting …') }}
      </span>
    </header>

    <nav class="tabs" :aria-label="tr('Areas')">
      <a
        v-for="t in TABS"
        :key="t.id"
        :href="`#${t.id}`"
        class="tab"
        :aria-current="tab === t.id ? 'page' : undefined"
        @click.prevent="choose(t.id)"
      >
        {{ tr(t.name) }}<span v-if="tabDot[t.id]" class="tab-dot" :aria-label="tr('(note)')" />
      </a>
    </nav>

    <a v-if="updateBanner" href="#software" class="banner" @click.prevent="go('software')" :class="{ bad: updateBanner.bad }">
      {{ updateBanner.text }} <span aria-hidden="true">›</span>
    </a>

    <a v-if="state?.safe_mode" href="#plugins" class="banner bad" @click.prevent="go('plugins')">
      {{ tr('Safe mode: plugins are switched off for now') }} <span aria-hidden="true">›</span>
    </a>

    <p v-if="error" class="error" role="alert">
      {{ error }}
    </p>

    <template v-if="state && settings">
      <div v-show="tab === 'display'">
      <!-- now: the real image from the display -->
      <section class="card now" :aria-label="tr('Now on the display')">
        <div class="preview">
          <img v-if="preview" :src="preview" :alt="tr('Preview of the display')">
        </div>
        <div class="row">
          <div class="label">
            <strong>{{ shownSlot ? trName(shownSlot.name) : '–' }}</strong>
            <span class="help">
              {{ status.idle ? `${tr('Idle')} · ` : '' }}{{ levelText }}
            </span>
          </div>
          <button class="btn" type="button" @click="next()">
            {{ tr('Next view') }}
          </button>
        </div>
        <a v-if="track" class="row track" :href="track.link || undefined" target="_blank" rel="noopener">
          <img v-if="track.cover_id" :src="`/api/recognition/cover?id=${track.cover_id}`" alt="" class="cover">
          <span class="label">
            <strong>{{ track.title }}</strong>
            <span class="help">{{ [track.artist, track.album].filter(Boolean).join(' · ') }}</span>
            <span v-if="track.collection" class="help owned">{{ tr('From your collection') }}{{ track.collection.format ? ` · ${track.collection.format}` : '' }}</span>
          </span>
        </a>
      </section>

      <!-- views -->
      <h2 id="views">{{ tr('Views') }}</h2>
      <section class="card">
        <template v-for="(s, i) in slots" :key="s.uid">
          <div class="row slot-row" :class="{ off: !s.enabled || !s.available }">
            <button
              type="button"
              class="select"
              role="radio"
              :aria-checked="settings.current === s.uid"
              :aria-label="tr('Show {name} now', { name: trName(s.name) })"
              :disabled="!s.available"
              @click="setCurrent(s.uid)"
            >
              <span class="radio" />
            </button>
            <button type="button" class="label name" :aria-expanded="open === s.uid" @click="open = open === s.uid ? null : s.uid">
              <span class="title">
                <PaletteChip :palette="palettesById[s.palette]" />
                {{ trName(s.name) }}
              </span>
              <span class="help">
                <template v-if="!s.available">{{ tr('Widget missing') }}</template>
                <template v-else-if="status.broken?.includes(s.uid)">{{ tr('Error – see log') }}</template>
                <template v-else>{{ widgetNames(s) }} · {{ palettesById[s.palette]?.name }}</template>
              </span>
            </button>
            <button class="icon-btn" type="button" :disabled="i === 0" :aria-label="tr('Move {name} up', { name: trName(s.name) })" @click="move(s.uid, -1)">
              ↑
            </button>
            <button class="icon-btn" type="button" :disabled="i === slots.length - 1" :aria-label="tr('Move {name} down', { name: trName(s.name) })" @click="move(s.uid, 1)">
              ↓
            </button>
            <AppSwitch
              :label="tr('Show {name} when switching through', { name: trName(s.name) })"
              :model-value="s.enabled"
              :disabled="!canDisable(s.uid)"
              @update:model-value="updateSlot(s.uid, { enabled: $event })"
            />
          </div>
          <SlotEditor
            v-if="open === s.uid"
            :slot="s"
            :effects="effectsByType"
            :palettes="state.palettes"
            :can-delete="canDelete(s.uid)"
            @duplicated="open = $event"
            @deleted="open = null"
            @edit="editing = s.uid"
          />
        </template>

        <div class="row add">
          <button v-if="!adding" type="button" class="btn" @click="adding = true">
            {{ tr('+ Add view') }}
          </button>
          <div v-else class="adder">
            <span class="muted small">{{ tr('Start with a template') }}</span>
            <div class="effects">
              <button v-for="t in templates" :key="t.id" type="button" class="btn" @click="add({ template: t.id })">
                {{ t.name }}
              </button>
            </div>
            <span class="muted small">{{ tr('Or with one widget across the whole display') }}</span>
            <div class="effects">
              <button
                v-for="e in state.effects"
                :key="e.type"
                type="button"
                class="btn"
                :disabled="atMax(e.type)"
                :title="atMax(e.type) ? tr('{name} already exists', { name: e.name }) : undefined"
                @click="add({ type: e.type })"
              >
                {{ e.name }}
              </button>
            </div>
            <div>
              <button type="button" class="btn ghost" @click="adding = false">
                {{ tr('Cancel') }}
              </button>
            </div>
          </div>
        </div>
      </section>
      <p class="note muted">
        {{ tr('The button on the stand switches through the views that are on, in this order. Expand a view and choose “Edit layout” to arrange widgets.') }}
      </p>
      </div>

      <div v-show="tab === 'music'">
        <h2>{{ tr('Music recognition') }}</h2>
        <RecognitionSettings />

        <h2>{{ tr('Library') }}</h2>
        <LibrarySettings />

        <h2>{{ tr('Listening log') }}</h2>
        <ListeningLog />

        <h2>Discogs</h2>
        <DiscogsSettings />
      </div>

      <div v-show="tab === 'devices'">
        <DevicesSettings :active="tab === 'devices'" />
      </div>

      <div v-show="tab === 'plugins'">
        <h2>{{ tr('Plugins') }}</h2>
        <PluginsSettings />
      </div>

      <div v-show="tab === 'system'">
      <h2 id="language">{{ tr('Language') }}</h2>
      <section class="card">
        <SettingField
          v-for="g in state.global_schema.filter(x => x.key === 'language')"
          :key="g.key"
          :setting="g"
          :value="settings.globals[g.key]"
          @change="setGlobal(g.key, $event)"
        />
      </section>

      <h2 id="sound">{{ tr('Sound') }}</h2>
      <section class="card">
        <SettingField
          v-for="g in state.global_schema.filter(x => !['idle_after', 'language', 'wled'].includes(x.key))"
          :key="g.key"
          :setting="g"
          :value="settings.globals[g.key]"
          @change="setGlobal(g.key, $event)"
        />
      </section>

      <h2>{{ tr('System') }}</h2>
      <SystemSettings />

      <h2>Software</h2>
      <SoftwareSettings />

      <template v-if="auth?.protected">
        <h2 id="access">{{ tr('Access') }}</h2>
        <AccessSettings />
      </template>
      </div>

      <LayoutEditor v-if="editing" :uid="editing" @close="editing = null" />

      <footer class="muted foot">
        {{ tr('Microphone') }}: {{ state.source }} · {{ status.fps?.toFixed(0) ?? '–' }} fps · {{ tr('Interface') }} v{{ state.api_version }}
      </footer>
    </template>
  </main>
</template>

<style scoped>
.head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.logo {
  display: block; height: 30px; aspect-ratio: 3871 / 1080; background: currentColor;
  mask: url('/logo.svg') no-repeat left center / contain; -webkit-mask: url('/logo.svg') no-repeat left center / contain;
}
.conn { font-size: 13px; color: var(--muted); display: inline-flex; align-items: center; gap: 6px; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.conn.on .dot { background: var(--ok); }

.error {
  background: color-mix(in srgb, var(--danger) 12%, var(--card)); color: var(--danger);
  padding: 12px 16px; border-radius: 12px;
}
.banner {
  display: block; margin-top: 12px; padding: 12px 16px; border-radius: 12px; text-decoration: none;
  background: color-mix(in srgb, var(--accent) 14%, var(--card)); color: var(--accent); font-weight: 500;
}
.banner.bad { background: color-mix(in srgb, var(--danger) 14%, var(--card)); color: var(--danger); }
.error.lone { max-width: 420px; margin: 40px auto; }

.now { margin-top: 16px; }

.tabs {
  position: sticky; top: 0; z-index: 5; display: flex; gap: 4px; margin: 16px -16px 0; padding: 8px 16px;
  background: color-mix(in srgb, var(--bg) 85%, transparent); backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px); overflow-x: auto; scrollbar-width: none;
}
.tabs::-webkit-scrollbar { display: none; }
.tab {
  position: relative; flex: none; padding: 7px 14px; border-radius: 999px; text-decoration: none;
  color: var(--muted); font-size: 15px; font-weight: 500; white-space: nowrap;
}
.tab:hover { color: var(--text); }
.tab[aria-current="page"] { background: var(--card); color: var(--text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08); }
.tab:focus-visible { outline: 3px solid var(--accent); outline-offset: 1px; }
.tab-dot {
  display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--accent);
  margin-left: 6px; vertical-align: 2px;
}
@media (max-width: 420px) {
  .tabs { gap: 0; }
  .tab { padding: 7px 7px; font-size: 13.5px; } /* all five fit on a phone */
}
.preview { aspect-ratio: 4 / 1; background: #000; }
.preview img { display: block; width: 100%; height: 100%; object-fit: contain; }

.track { gap: 12px; text-decoration: none; color: inherit; }
.owned::before { content: ''; display: inline-block; width: 9px; height: 9px; margin-right: 6px; border-radius: 50%;
  background: radial-gradient(circle, transparent 0 22%, currentColor 24%); vertical-align: -1px; }
.track .cover { width: 44px; height: 44px; border-radius: 6px; object-fit: cover; flex: none; }
.effects .btn:disabled { opacity: 0.4; cursor: default; }

.slot-row { gap: 6px; }
.slot-row.off .name { opacity: 0.45; }
.name { text-align: left; background: none; border: 0; padding: 0; cursor: pointer; }
.title { display: inline-flex; align-items: center; gap: 8px; }
.select { border: 0; background: none; padding: 6px; cursor: pointer; }
.select:disabled { cursor: default; opacity: 0.4; }
.radio { display: block; width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--muted); }
.select[aria-checked="true"] .radio { border: 7px solid var(--accent); }
.select:focus-visible, .name:focus-visible { outline: 3px solid var(--accent); border-radius: 8px; }

.add { border-top: 1px solid var(--line); flex-wrap: wrap; }
.effects { display: flex; flex-wrap: wrap; gap: 6px; }
.adder { display: flex; flex-direction: column; gap: 8px; flex: 1; }
.small { font-size: 13px; }
.btn.ghost { background: transparent; color: var(--muted); }

.note { font-size: 13px; margin: 8px 4px 0; }
.foot { font-size: 13px; text-align: center; margin-top: 40px; }
</style>
