<script setup lang="ts">
// Layout editor of a view (full screen). At the top the layouts of the view as tabs and below them, in which
// states the selected layout is shown (mic muted, idle, song recognized, song not recognized; Default
// takes all others). "+ Add layout" asks first: empty or from a template. Then the display as a grid
// with the real live picture and the widget bar,
// on the right (phone: sheet from the bottom) the settings of the selected widget.
// While the editor is open, the stand shows exactly the selected layout – with an example song if it is shown
// for "Song recognized".
import type { Effect, Layout, StandState, Template, Widget } from '~/types'
import { type Box, COLS, MAX_LAYOUTS, MAX_WIDGETS, ROWS, STATES, STATE_HELP, STATE_LABELS, clampBox, findSpot, resolve } from '~/utils/layout'

const props = defineProps<{ uid: string }>()
const emit = defineEmits<{ close: [] }>()

const { state, status, preview, error, setWidgets, addWidget, addLayout, updateLayout, deleteLayout, updateSlot,
  setGlobal, editorPreview, notifyPreview } = useStand()

const slot = computed(() => state.value?.settings.slots.find(s => s.uid === props.uid))
const layouts = computed<Layout[]>(() => slot.value?.layouts ?? [])
const effects = computed<Record<string, Effect>>(() => Object.fromEntries((state.value?.effects ?? []).map(e => [e.type, e])))
const palettes = computed(() => state.value?.palettes ?? [])

// ---------- selected layout ----------
// at first the one the display is showing (if this view is running), otherwise Default
const lid = ref<string>(
  (status.value.shown === props.uid && layouts.value.some(l => l.id === status.value.layout) && status.value.layout)
  || layouts.value[0]?.id || '')
const layout = computed(() => layouts.value.find(l => l.id === lid.value) ?? layouts.value[0])
const isStandard = computed(() => layout.value?.id === layouts.value[0]?.id)
watch(layouts, (ls) => { if (ls.length && !ls.some(l => l.id === lid.value)) lid.value = ls[0]!.id })
const widgets = computed(() => layout.value?.widgets ?? [])
const selected = ref<string | null>(null)
const selWidget = computed(() => widgets.value.find(w => w.id === selected.value) ?? null)
watch(lid, () => { selected.value = null; renaming.value = false; confirmDelete.value = false })

function selectLayout(id: string) {
  lid.value = id
}

// ---------- preview on the stand ----------
// if the layout shows "Song recognized" and something else too, you can choose whether with an example song (otherwise without)
const withTrack = ref((status.value.recognition?.state ?? 'off') !== 'off')
const trackToggle = computed(() => !!layout.value && layout.value.states.includes('track') && layout.value.states.length > 1)
const previewState = computed<StandState>(() => {
  const st = layout.value?.states ?? []
  if (st.includes('track') && (withTrack.value || st.length === 1)) return 'track'
  return (['no_track', 'idle', 'muted'] as StandState[]).find(s => st.includes(s)) ?? 'no_track'
})
let keepAlive: ReturnType<typeof setInterval> | null = null
const pushPreview = () => editorPreview(props.uid, lid.value, previewState.value)
onMounted(() => {
  pushPreview()
  keepAlive = setInterval(pushPreview, 5000)
  window.addEventListener('keydown', onGlobalKey)
})
onBeforeUnmount(() => {
  if (keepAlive) clearInterval(keepAlive)
  window.removeEventListener('keydown', onGlobalKey)
  editorPreview(null)
})
watch([lid, previewState, () => props.uid], pushPreview)

// ---------- notices ----------
const toast = ref('')
let toastTimer: ReturnType<typeof setTimeout> | null = null
function say(msg: string) {
  toast.value = msg
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = ''), 4000)
}

// ---------- states of the selected layout ----------
const idleAfter = computed(() => Number(state.value?.settings.globals.idle_after ?? 30))
function stateLabel(s: StandState) {
  if (s === 'idle') return idleAfter.value ? tr('Idle after {n} s', { n: idleAfter.value }) : tr('Idle (off)')
  return tr(STATE_LABELS[s])
}
const ownerOf = (s: StandState) => resolve(layouts.value, s)

async function toggleState(s: StandState) {
  const l = layout.value
  const own = ownerOf(s)
  if (!l || !own) return
  if (isStandard.value) {
    if (own.id === l.id)
      return say(tr('Default shows all states that no other layout has. Choose another layout to give it this state.'))
    await updateLayout(props.uid, own.id, { states: own.states.filter(x => x !== s) })
    say(tr('For "{state}" Default is shown again now.', { state: tr(STATE_LABELS[s]) }))
  }
  else if (own.id === l.id) {
    await updateLayout(props.uid, l.id, { states: l.states.filter(x => x !== s) })
    say(tr('For "{state}" Default is shown now.', { state: tr(STATE_LABELS[s]) }))
  }
  else {
    await updateLayout(props.uid, l.id, { states: [...l.states, s] })
  }
}

// ---------- add, duplicate, rename, delete layouts ----------
const tooMany = () => say(tr('At most {n} layouts per view – one for each state and Default.', { n: MAX_LAYOUTS }))
async function duplicateLayout() {
  if (layouts.value.length >= MAX_LAYOUTS) return tooMany()
  const id = await addLayout(props.uid, { from: lid.value })
  if (!id) return
  lid.value = id
  say(tr('Copy added. Choose above when it is shown, then change the widgets.'))
}

// "+ Add layout": first the question what it starts with (empty or a layout of a template)
const creating = ref(false)
type TplWidget = Template['layouts'][number]['widgets'][number]
interface StartOption { key: string, name: string, hint: string, tid: string, index: number, widgets: TplWidget[] }
const startOptions = computed<StartOption[]>(() => {
  const out: StartOption[] = []
  for (const t of (state.value?.templates ?? []).filter(t => t.available)) {
    t.layouts.forEach((l, i) => {
      const ws = l.widgets.filter(w => effects.value[w.type])
      if (!ws.length) return
      out.push({
        key: `${t.id}/${i}`,
        name: i === 0 ? t.name : `${t.name} · ${l.name}`,
        hint: l.states.length ? tr('meant for {states}', { states: l.states.map(s => tr(STATE_LABELS[s])).join(', ') }) : '',
        tid: t.id,
        index: i,
        widgets: ws,
      })
    })
  }
  return out
})
function startCreate() {
  if (layouts.value.length >= MAX_LAYOUTS) return tooMany()
  selected.value = null
  closeSheet()
  creating.value = true
}
async function create(o: StartOption | null) {
  const id = await addLayout(props.uid, o ? { template: o.tid, template_layout: o.index } : { blank: true })
  if (!id) return
  creating.value = false
  lid.value = id
  say(o ? tr('"{name}" added. Choose above when it is shown.', { name: o.name }) : tr('Empty layout added. Add widgets below and choose above when it is shown.'))
}

const renaming = ref(false)
const layoutName = ref('')
const nameInput = ref<HTMLInputElement | null>(null)
async function startRename() {
  layoutName.value = trName(layout.value?.name ?? '')
  renaming.value = true
  await nextTick()
  nameInput.value?.select()
}
function saveRename() {
  if (!renaming.value) return
  renaming.value = false
  const v = layoutName.value.trim()
  if (v && layout.value && v !== layout.value.name && v !== trName(layout.value.name)) updateLayout(props.uid, layout.value.id, { name: v })
}

const confirmDelete = ref(false)
let confirmTimer: ReturnType<typeof setTimeout> | null = null
async function removeLayout() {
  const l = layout.value
  if (!l || isStandard.value) return
  if (!confirmDelete.value) {
    confirmDelete.value = true
    if (confirmTimer) clearTimeout(confirmTimer)
    confirmTimer = setTimeout(() => (confirmDelete.value = false), 4000)
    return
  }
  confirmDelete.value = false
  history.value = history.value.filter(h => h.lid !== l.id)
  const ok = await deleteLayout(props.uid, l.id)
  if (ok) {
    lid.value = layouts.value[0]?.id ?? ''
    say(l.states.length ? tr('"{name}" deleted. Default now shows its states.', { name: trName(l.name) }) : tr('"{name}" deleted.', { name: trName(l.name) }))
  }
}

// ---------- changes with undo (widgets of a layout) ----------
interface Snapshot { lid: string, widgets: Widget[] }
const history = ref<Snapshot[]>([])
let lastKey = ''
let lastAt = 0
const copy = (ws: Widget[]): Widget[] => JSON.parse(JSON.stringify(ws))

// coalesce: quick successive changes of the same value (slider) are one step
function remember(coalesce?: string) {
  const now = Date.now()
  if (coalesce && coalesce === lastKey && now - lastAt < 2000) {
    lastAt = now
    return
  }
  lastKey = coalesce ?? ''
  lastAt = now
  history.value.push({ lid: lid.value, widgets: copy(widgets.value) })
  if (history.value.length > 50) history.value.shift()
}

async function commit(list: Widget[], coalesce?: string) {
  remember(coalesce)
  const ok = await setWidgets(props.uid, lid.value, list)
  if (!ok) history.value.pop()
}

async function undo() {
  const prev = history.value.pop()
  if (!prev || !layouts.value.some(l => l.id === prev.lid)) return
  lastKey = ''
  if (prev.lid !== lid.value) lid.value = prev.lid
  await setWidgets(props.uid, prev.lid, prev.widgets)
  if (selected.value && !widgets.value.some(w => w.id === selected.value)) selected.value = null
}

function removeWidget(id: string) {
  if (widgets.value.length <= 1) return say(tr('A layout needs at least one widget.'))
  if (selected.value === id) selected.value = null
  commit(widgets.value.filter(w => w.id !== id))
}

// ---------- layers ----------
// desktop: list always on the right above the settings. Phone: sheet with tabs "Widget" and "Layers".
const sheetTab = ref<'widget' | 'layers'>('widget')
const layersOpen = ref(false)
watch(selected, (id) => { if (id) sheetTab.value = 'widget' })
function openLayers() {
  layersOpen.value = true
  sheetTab.value = 'layers'
}
function closeSheet() {
  selected.value = null
  layersOpen.value = false
}
function reorder(list: Widget[]) {
  commit(list)
}
function setHidden(id: string, hidden: boolean) {
  commit(widgets.value.map(w => (w.id === id ? { ...w, hidden } : w)))
  if (hidden) say(tr('Hidden – it stays in the layout, the eye brings it back.'))
}

function onInspectorChange(w: Widget, coalesce?: string) {
  commit(widgets.value.map(x => (x.id === w.id ? w : x)), coalesce)
}

async function duplicateSelected() {
  const w = selWidget.value
  const e = w && effects.value[w.type]
  if (!w || !e) return
  if (widgets.value.length >= MAX_WIDGETS) return say(tr('At most {n} widgets per layout.', { n: MAX_WIDGETS }))
  // try the same size first, otherwise any that fits
  const spot = findSpot(widgets.value, { ...e, min_size: [w.w, w.h], default_size: [w.w, w.h] }, undefined, effects.value)
    ?? findSpot(widgets.value, e, undefined, effects.value)
  remember()
  const before = new Set(widgets.value.map(x => x.id))
  const ok = await setWidgets(props.uid, lid.value, [...widgets.value, { ...w, ...(spot ?? { x: w.x, y: w.y }), id: '', settings: { ...w.settings } }])
  if (!spot) say(tr('The copy lies exactly on top of "{name}" – drag it to move it.', { name: e.name }))
  if (!ok) return history.value.pop()
  selected.value = widgets.value.find(x => !before.has(x.id))?.id ?? null
}

// ---------- widget bar ----------
const categories = [
  { id: 'klang', name: 'Sound' },
  { id: 'lied', name: 'Song' },
  { id: 'sonstiges', name: 'Other' },
]
const library = computed(() => {
  const all = [...(state.value?.effects ?? [])].sort((a, b) => a.order - b.order)
  const known = new Set(categories.map(c => c.id))
  return categories
    .map(c => ({ ...c, items: all.filter(e => (known.has(e.category) ? e.category : 'sonstiges') === c.id) }))
    .filter(c => c.items.length)
})

const hasType = (l: Layout[], type: string) => l.some(x => x.widgets.some(w => w.type === type))
function atMax(e: Effect) {
  if (e.max_slots == null || hasType(layouts.value, e.type)) return false
  const used = (state.value?.settings.slots ?? []).filter(s => s.uid !== props.uid && hasType(s.layouts, e.type)).length
  return used >= e.max_slots
}

const placeFor = (e: Effect, at?: { x: number, y: number }) => findSpot(widgets.value, e, at, effects.value)

async function add(e: Effect, at?: { x: number, y: number }) {
  if (atMax(e)) return say(tr('"{name}" can be on the stand at most {n}×.', { name: e.name, n: e.max_slots ?? 1 }))
  if (widgets.value.length >= MAX_WIDGETS) return say(tr('At most {n} widgets per layout.', { n: MAX_WIDGETS }))
  const spot = placeFor(e, at)
  // no free space: on top as the topmost layer (in default size, at that place or top left)
  const place = spot ?? clampBox({ x: at?.x ?? 0, y: at?.y ?? 0, w: e.default_size[0], h: e.default_size[1] })
  remember()
  const id = await addWidget(props.uid, lid.value, e.type, place)
  if (id && !spot) say(tr('"{name}" lies on top of the others as the topmost layer.', { name: e.name }))
  if (!id) return history.value.pop()
  selected.value = id
}

// dragging from the bar (mouse/pen; with a finger tapping is enough)
const gridRef = ref<{ cellAt: (x: number, y: number) => { x: number, y: number } | null } | null>(null)
const libDrag = ref<{ e: Effect, sx: number, sy: number, x: number, y: number, moving: boolean } | null>(null)
const ghost = ref<(Box & { ok: boolean }) | null>(null)
let suppressClick = false

function libDown(ev: PointerEvent, e: Effect) {
  if (ev.pointerType === 'touch' || ev.button !== 0 || atMax(e)) return
  libDrag.value = { e, sx: ev.clientX, sy: ev.clientY, x: ev.clientX, y: ev.clientY, moving: false }
  window.addEventListener('pointermove', libMove)
  window.addEventListener('pointerup', libUp, { once: true })
}
function libMove(ev: PointerEvent) {
  const d = libDrag.value
  if (!d) return
  d.x = ev.clientX
  d.y = ev.clientY
  if (!d.moving && Math.hypot(d.x - d.sx, d.y - d.sy) < 6) return
  d.moving = true
  const cell = gridRef.value?.cellAt(d.x, d.y)
  if (!cell) {
    ghost.value = null
    return
  }
  const spot = placeFor(d.e, cell)
  ghost.value = { ...(spot ?? clampBox({ ...cell, w: d.e.default_size[0], h: d.e.default_size[1] })), ok: true }
}
function libUp(ev: PointerEvent) {
  window.removeEventListener('pointermove', libMove)
  const d = libDrag.value
  libDrag.value = null
  ghost.value = null
  if (!d?.moving) return
  suppressClick = true
  setTimeout(() => (suppressClick = false), 0)
  const cell = gridRef.value?.cellAt(ev.clientX, ev.clientY)
  if (cell) add(d.e, cell)
}
function libClick(e: Effect) {
  if (!suppressClick) add(e)
}

// mini picture (templates and layout tabs)
const boxStyle = (w: Box) => ({
  left: `${(w.x / COLS) * 100}%`,
  top: `${(w.y / ROWS) * 100}%`,
  width: `${(w.w / COLS) * 100}%`,
  height: `${(w.h / ROWS) * 100}%`,
})

// ---------- name of the view, idle delay ----------
const name = ref(trName(slot.value?.name ?? ''))
watch(() => slot.value?.name, v => (name.value = trName(v ?? '')))
function saveName() {
  const v = name.value.trim()
  if (!v || !slot.value) name.value = trName(slot.value?.name ?? '')
  else if (v !== slot.value.name && v !== trName(slot.value.name)) updateSlot(props.uid, { name: v })
}
const idleSetting = computed(() => state.value?.global_schema.find(s => s.key === 'idle_after'))

// ---------- keys ----------
function onGlobalKey(ev: KeyboardEvent) {
  const t = ev.target as HTMLElement
  const typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT')
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'z' && !typing) {
    ev.preventDefault()
    undo()
  }
  else if (ev.key === 'Escape' && !typing) {
    if (creating.value) creating.value = false
    else if (selected.value) selected.value = null
    else emit('close')
  }
}

// view disappeared (deleted elsewhere)
watch(slot, (s) => { if (!s) emit('close') })
</script>

<template>
  <div v-if="slot && layout" class="editor-page" role="dialog" aria-modal="true" :aria-label="tr('Edit layouts of {name}', { name: trName(slot.name) })">
    <header class="bar">
      <button type="button" class="back" @click="emit('close')">
        <span aria-hidden="true">‹</span><span class="wide-only"> {{ tr('Views') }}</span><span class="visually-hidden"> ({{ tr('back') }})</span>
      </button>
      <input
        v-model="name"
        class="name"
        maxlength="40"
        autocomplete="off"
        :aria-label="tr('Name of the view')"
        @blur="saveName"
        @keydown.enter="($event.target as HTMLInputElement).blur()"
      >
      <button type="button" class="btn" :disabled="!history.length" :aria-label="tr('Undo')" @click="undo">
        <span class="wide-only">{{ tr('Undo') }}</span><span class="narrow-only" aria-hidden="true">↶</span>
      </button>
      <button type="button" class="btn primary" @click="emit('close')">
        {{ tr('Done') }}
      </button>
    </header>

    <div class="body" :class="{ solo: creating }">
      <div class="main">
        <section class="layouts" :aria-label="tr('Layouts of this view')">
          <div class="sec-head">
            <span class="caps">{{ tr('Layouts of this view') }}</span>
            <span class="muted small wide-only">{{ tr('The stand shows a different layout depending on its state.') }}</span>
          </div>
          <div class="tabs" role="tablist">
            <button
              v-for="(l, i) in layouts"
              :key="l.id"
              type="button"
              role="tab"
              class="tab"
              :aria-selected="l.id === layout.id"
              @click="selectLayout(l.id)"
            >
              <span class="tab-pic" aria-hidden="true">
                <span v-for="w in l.widgets" :key="w.id" class="mini-box" :class="{ float: effects[w.type]?.floating, hidden: w.hidden }" :style="boxStyle(w)">
                  <WidgetIcon :type="w.type" :size="12" />
                </span>
              </span>
              <span class="tab-name">{{ trName(l.name) }}</span>
              <span class="tab-states" :class="{ none: !l.states.length }">
                {{ l.states.length ? l.states.map(s => tr(STATE_LABELS[s])).join(' · ') : (i ? tr('not used') : tr('never shown at the moment')) }}
              </span>
            </button>
            <button type="button" class="tab add" :class="{ active: creating }" :disabled="layouts.length >= MAX_LAYOUTS" :aria-pressed="creating" @click="startCreate">
              <span class="plus" aria-hidden="true">+</span>
              <span>{{ tr('Add layout') }}</span>
            </button>
          </div>

          <template v-if="!creating">

          <div class="states">
            <span class="states-lead">
              <template v-if="renaming">
                <input
                  ref="nameInput"
                  v-model="layoutName"
                  class="layout-name"
                  maxlength="40"
                  :aria-label="tr('Name of the layout')"
                  @blur="saveRename"
                  @keydown.enter="saveRename"
                  @keydown.escape.stop="renaming = false"
                >
              </template>
              <template v-else><strong>{{ quoted(trName(layout.name)) }}</strong> {{ tr('shown for') }}</template>
            </span>
            <div class="chips-row" role="group" :aria-label="tr('States for {name}', { name: trName(layout.name) })">
              <button
                v-for="s in STATES"
                :key="s"
                type="button"
                class="state"
                :class="{ on: ownerOf(s)?.id === layout.id }"
                :aria-pressed="ownerOf(s)?.id === layout.id"
                :title="tr(STATE_HELP[s])"
                :aria-label="ownerOf(s)?.id === layout.id ? stateLabel(s) : tr('{state}, now in {name}', { state: stateLabel(s), name: trName(ownerOf(s)?.name ?? '') })"
                @click="toggleState(s)"
              >
                <svg v-if="ownerOf(s)?.id === layout.id" width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 7.2l2.6 2.6L11 4.4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
                {{ stateLabel(s) }}
                <span v-if="ownerOf(s)?.id !== layout.id" class="owner">· {{ trName(ownerOf(s)?.name ?? '') }}</span>
              </button>
            </div>
            <span class="grow" />
            <div class="layout-actions">
              <button type="button" class="link" @click="startRename">
                {{ tr('Rename') }}
              </button>
              <button type="button" class="link" :disabled="layouts.length >= MAX_LAYOUTS" @click="duplicateLayout">
                {{ tr('Duplicate') }}
              </button>
              <button v-if="!isStandard" type="button" class="link danger" @click="removeLayout">
                {{ confirmDelete ? tr('Really delete?') : tr('Delete') }}
              </button>
            </div>
          </div>
          <p v-if="isStandard" class="muted small note">
            {{ tr('Default is shown in all states that no other layout has. Tap a grey state to bring it back here.') }}
          </p>
          <p v-else-if="!layout.states.length" class="muted small note">
            {{ tr('This layout is not shown in any state yet – tap one above.') }}
          </p>
          </template>
        </section>

        <section v-if="creating" class="card create" :aria-label="tr('Add a new layout')">
          <div class="lib-head">
            <strong>{{ tr('New layout – start with what?') }}</strong>
            <button type="button" class="link" @click="creating = false">
              {{ tr('Cancel') }}
            </button>
          </div>
          <p class="muted small create-lead">
            {{ tr('Afterwards you choose when it is shown and set up the widgets.') }}
          </p>
          <div class="tpl-list">
            <button type="button" class="tpl blank" @click="create(null)">
              <span class="tpl-pic" aria-hidden="true"><span class="blank-plus">+</span></span>
              <span class="tpl-name">{{ tr('Empty layout') }}</span>
              <span class="tpl-hint muted small">{{ tr('Add widgets yourself') }}</span>
            </button>
            <button v-for="o in startOptions" :key="o.key" type="button" class="tpl" @click="create(o)">
              <span class="tpl-pic" aria-hidden="true">
                <span v-for="(w, i) in o.widgets" :key="i" class="tpl-box" :style="boxStyle(w)">
                  <WidgetIcon :type="w.type" :size="14" />
                </span>
              </span>
              <span class="tpl-name">{{ o.name }}</span>
              <span v-if="o.hint" class="tpl-hint muted small">{{ o.hint }}</span>
            </button>
          </div>
        </section>

        <template v-else>

        <div v-if="trackToggle" class="toolbar">
          <div class="segmented" role="radiogroup" :aria-label="tr('Preview')">
            <button type="button" role="radio" :aria-checked="withTrack" @click="withTrack = true">
              {{ tr('With example song') }}
            </button>
            <button type="button" role="radio" :aria-checked="!withTrack" @click="withTrack = false">
              {{ tr('Without song') }}
            </button>
          </div>
          <span class="muted small wide-only">{{ tr('This is how it looks on the stand.') }}</span>
        </div>

        <LayoutGrid
          ref="gridRef"
          :widgets="widgets"
          :effects="effects"
          :selected="selected"
          :preview="preview"
          :ghost="ghost"
          @select="selected = $event"
          @change="commit"
          @remove="removeWidget"
          @problem="say"
        />
        <p class="muted small tip wide-only">
          {{ tr('Drag widgets to move them, drag the corners to resize. Keyboard: arrows move, Shift + arrows change the size.') }}
        </p>
        <p class="muted small tip narrow-only">
          <button type="button" class="link layers-btn" @click="openLayers">
            {{ tr('Layers') }} · {{ widgets.length }}
          </button>
          {{ tr('Tap a widget to set it up, move it or change its size.') }}
        </p>

        <p v-if="error" class="err" role="alert">
          {{ error }}
        </p>

        <section class="card lib" :aria-label="tr('Add widgets')">
          <div class="lib-head">
            <strong>Widgets</strong>
            <span class="muted small">{{ tr('Tap to add it in a free spot') }}<span class="wide-only">{{ tr(', or drag it onto the display') }}</span>.</span>
          </div>
          <div v-for="c in library" :key="c.id" class="cat">
            <span class="cat-name">{{ tr(c.name) }}</span>
            <div class="chips">
              <button
                v-for="e in c.items"
                :key="e.type"
                type="button"
                class="chip"
                :disabled="atMax(e)"
                :title="atMax(e) ? tr('{name} is already in another view', { name: e.name }) : tr('Add {name}', { name: e.name })"
                @pointerdown="libDown($event, e)"
                @click="libClick(e)"
              >
                <WidgetIcon :type="e.type" :size="18" />
                {{ e.name }}
              </button>
            </div>
          </div>
        </section>

        </template>
      </div>

      <aside v-if="!creating" class="side" :class="{ open: !!selWidget || layersOpen }">
        <div class="sheet-tabs narrow-only">
          <div class="segmented" role="tablist" :aria-label="tr('Sheet')">
            <button type="button" role="tab" :aria-selected="sheetTab === 'widget'" :aria-checked="sheetTab === 'widget'" @click="sheetTab = 'widget'">
              Widget
            </button>
            <button type="button" role="tab" :aria-selected="sheetTab === 'layers'" :aria-checked="sheetTab === 'layers'" @click="sheetTab = 'layers'">
              {{ tr('Layers') }} · {{ widgets.length }}
            </button>
          </div>
          <button type="button" class="sheet-close" :aria-label="tr('Close')" @click="closeSheet">
            ×
          </button>
        </div>
        <LayerList
          :class="{ 'm-off': sheetTab !== 'layers' }"
          :widgets="widgets"
          :effects="effects"
          :selected="selected"
          @select="selected = $event"
          @reorder="reorder"
          @hide="setHidden"
        />
        <p class="muted small m-hint narrow-only" :class="{ 'm-off': sheetTab !== 'layers' }">
          {{ tr('Drag the handle to reorder, the eye hides. Tapping opens the layer in the "Widget" tab.') }}
        </p>
        <WidgetInspector
          v-if="selWidget"
          :class="{ 'm-off': sheetTab !== 'widget' }"
          :key="selWidget.id"
          :widget="selWidget"
          :effect="effects[selWidget.type]"
          :effects="effects"
          :others="widgets.filter((w: Widget) => w.id !== selWidget!.id)"
          :palettes="palettes"
          :slot-palette="slot.palette"
          @change="onInspectorChange"
          @duplicate="duplicateSelected"
          @remove="removeWidget(selWidget!.id)"
          @close="selected = null"
          @problem="say"
          @preview="notifyPreview"
        />
        <div v-else class="view-props" :class="{ 'm-off': sheetTab !== 'widget' }">
          <strong>{{ tr('View') }}</strong>
          <label class="lab" for="view-name">{{ tr('Name') }}</label>
          <input
            id="view-name"
            v-model="name"
            class="name-field"
            maxlength="40"
            autocomplete="off"
            @blur="saveName"
            @keydown.enter="($event.target as HTMLInputElement).blur()"
          >
          <span class="lab">{{ tr('Colour') }}</span>
          <span class="muted small">{{ tr('For all widgets set to "Like the view".') }}</span>
          <div class="swatches" role="radiogroup" :aria-label="tr('Colour of the view')">
            <button
              v-for="p in palettes"
              :key="p.id"
              type="button"
              role="radio"
              class="swatch"
              :aria-checked="slot.palette === p.id"
              @click="updateSlot(uid, { palette: p.id })"
            >
              <PaletteChip :palette="p" :size="22" />
              {{ p.name }}
            </button>
          </div>
          <div v-if="idleSetting" class="idle">
            <SettingField :setting="idleSetting" :value="state!.settings.globals.idle_after!" @change="setGlobal('idle_after', $event)" />
            <span class="muted small">{{ tr('Applies to all views.') }}</span>
          </div>
          <p class="muted small hint">
            {{ tr('Tap a widget on the display to set it up.') }}
          </p>
        </div>
      </aside>
    </div>

    <div v-if="libDrag?.moving" class="drag-pill" :style="{ left: `${libDrag.x}px`, top: `${libDrag.y}px` }" aria-hidden="true">
      <WidgetIcon :type="libDrag.e.type" :size="16" /> {{ libDrag.e.name }}
    </div>

    <p v-if="toast" class="toast" :class="{ high: !!selWidget }" role="status">
      {{ toast }}
    </p>
  </div>
</template>

<style scoped>
.editor-page {
  position: fixed; inset: 0; z-index: 50; background: var(--bg); overflow-y: auto;
  display: flex; flex-direction: column;
}
.bar {
  position: sticky; top: 0; z-index: 5; display: flex; align-items: center; gap: 10px;
  padding: 10px 20px; background: color-mix(in srgb, var(--bg) 85%, transparent);
  backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); border-bottom: 1px solid var(--line);
}
.back { border: 0; background: none; color: var(--accent); cursor: pointer; font-size: 16px; padding: 6px 4px; white-space: nowrap; }
.back:focus-visible { outline: 3px solid var(--accent); border-radius: 8px; }
.name {
  flex: 1; min-width: 0; font: inherit; font-size: 20px; font-weight: 600; color: inherit; text-align: center;
  background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 4px 8px;
}
.name:hover { border-color: var(--line); }
.name:focus { outline: 3px solid var(--accent); background: var(--card); }
.btn:disabled { opacity: 0.4; cursor: default; }

.body {
  display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 20px; align-items: start;
  width: 100%; max-width: 1400px; margin: 0 auto; padding: 16px 20px 40px;
}
.main { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.small { font-size: 13px; }
.narrow-only { display: none; }
.toolbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.tip { margin: 0 4px; }
.err { background: color-mix(in srgb, var(--danger) 12%, var(--card)); color: var(--danger); padding: 10px 14px; border-radius: 12px; margin: 0; }

.segmented { display: inline-flex; background: var(--fill); border-radius: 10px; padding: 2px; gap: 2px; }
.segmented button { border: 0; background: transparent; padding: 6px 14px; border-radius: 8px; cursor: pointer; font-size: 14px; }
.segmented button[aria-checked="true"] { background: var(--card); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15); font-weight: 600; }
.segmented button:focus-visible { outline: 3px solid var(--accent); }

.lib { user-select: none; -webkit-user-select: none; }
.lib, .tpls { padding: 14px 16px 16px; display: flex; flex-direction: column; gap: 12px; overflow: visible; }
.lib-head { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.cat { display: flex; gap: 12px; align-items: flex-start; }
.cat-name { width: 84px; flex: none; color: var(--muted); font-size: 13px; padding-top: 7px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-flex; align-items: center; gap: 7px; border: 1px solid var(--line); background: var(--card);
  border-radius: 10px; padding: 6px 12px 6px 9px; cursor: grab; font-size: 14px; user-select: none; -webkit-user-select: none;
}
.chip:hover:not(:disabled) { border-color: var(--accent); }
.chip:disabled { opacity: 0.4; cursor: default; }
.chip:focus-visible { outline: 3px solid var(--accent); }

.tpl-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 10px; }
.tpl {
  display: flex; flex-direction: column; gap: 6px; border: 1px solid var(--line); background: var(--card);
  border-radius: 12px; padding: 8px; cursor: pointer; text-align: left;
}
.tpl:hover { border-color: var(--accent); }
.tpl:focus-visible { outline: 3px solid var(--accent); }
.tpl-pic { position: relative; aspect-ratio: 4 / 1; background: #000; border-radius: 4px; overflow: hidden; }
.tpl-box {
  position: absolute; display: grid; place-items: center; color: rgba(255, 255, 255, 0.75);
  outline: 1px solid rgba(255, 255, 255, 0.35); outline-offset: -2px; border-radius: 3px; background: rgba(255, 255, 255, 0.06);
}
.tpl-name { font-size: 14px; font-weight: 500; }
.tpl-hint { margin-top: -4px; }
.body.solo { grid-template-columns: minmax(0, 1fr); }
.create { display: flex; flex-direction: column; gap: 10px; }
.create .lib-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
.create-lead { margin: -4px 0 4px; }
.blank .tpl-pic { display: grid; place-items: center; outline: 1px dashed rgba(255, 255, 255, 0.3); outline-offset: -4px; }
.blank-plus { font-size: 26px; color: rgba(255, 255, 255, 0.6); line-height: 1; }
.tab.add.active { border-color: var(--accent); color: var(--accent); }

.sheet-tabs { display: none; }
.side { position: sticky; top: 72px; background: var(--card); border-radius: var(--radius); max-height: calc(100vh - 90px); overflow-y: auto; }
.view-props { display: flex; flex-direction: column; gap: 8px; padding: 18px; }
.view-props strong { font-size: 20px; margin-bottom: 4px; }
.view-props .lab { font-weight: 500; margin-top: 6px; }
.name-field {
  font: inherit; color: inherit; background: var(--fill); border: 1px solid transparent; border-radius: 10px; padding: 8px 10px;
}
.name-field:focus { outline: 3px solid var(--accent); background: var(--card); }
.swatches { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
.swatch {
  display: inline-flex; align-items: center; gap: 6px; border: 2px solid transparent; background: var(--fill);
  border-radius: 999px; padding: 3px 10px 3px 3px; cursor: pointer; font-size: 13px;
}
.swatch[aria-checked="true"] { border-color: var(--accent); background: var(--card); }
.swatch:focus-visible { outline: 3px solid var(--accent); }
.hint { margin: 10px 0 0; padding-top: 12px; border-top: 1px solid var(--line); }

.drag-pill {
  position: fixed; z-index: 60; transform: translate(-50%, -130%); pointer-events: none;
  display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 10px;
  background: #2997ff; color: #fff; font-size: 14px; font-weight: 600; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
}
.toast {
  position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); z-index: 70; margin: 0;
  max-width: min(560px, calc(100vw - 32px)); padding: 10px 16px; border-radius: 12px;
  background: #1d1d1f; color: #fff; font-size: 14px; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
}


/* layouts: tabs and states */
.layouts { display: flex; flex-direction: column; gap: 10px; }
.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.caps { font-size: 13px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); }
.tabs { display: flex; gap: 12px; overflow-x: auto; padding: 2px 2px 4px; scrollbar-width: thin; }
.tab {
  display: flex; flex-direction: column; gap: 6px; width: 200px; flex: none; text-align: left; cursor: pointer;
  padding: 8px 8px 10px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; font: inherit; color: inherit;
}
.tab:hover { border-color: color-mix(in srgb, var(--accent) 60%, var(--line)); }
.tab[aria-selected="true"] { border: 2px solid var(--accent); padding: 7px 7px 9px; box-shadow: 0 4px 14px color-mix(in srgb, var(--accent) 16%, transparent); }
.tab:focus-visible { outline: 3px solid var(--accent); }
.tab-pic { position: relative; aspect-ratio: 4 / 1; background: #000; border-radius: 5px; overflow: hidden; }
.mini-box {
  position: absolute; display: grid; place-items: center; color: rgba(255, 255, 255, 0.75);
  outline: 1px solid rgba(255, 255, 255, 0.3); outline-offset: -2px; border-radius: 3px; background: rgba(255, 255, 255, 0.06);
}
.mini-box.float { outline-color: rgba(255, 214, 10, 0.7); }
.mini-box.hidden { opacity: 0.25; }
.tab-name { font-size: 14px; font-weight: 600; padding: 0 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tab-states { font-size: 12px; color: var(--muted); padding: 0 2px; line-height: 16px; }
.tab[aria-selected="true"] .tab-states { color: var(--accent); }
.tab-states.none { font-style: italic; }
.tab.add {
  width: 132px; align-items: center; justify-content: center; gap: 4px; background: transparent;
  border: 1.5px dashed var(--line); color: var(--accent); font-size: 13px; font-weight: 500; text-align: center;
}
.tab.add .plus { font-size: 24px; line-height: 1; }
.tab.add:disabled { opacity: 0.4; cursor: default; }

.states {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 10px 12px; background: var(--card); border-radius: 12px;
}
.states-lead { font-size: 14px; white-space: nowrap; padding-right: 2px; }
.layout-name { font: inherit; font-weight: 600; color: inherit; background: var(--fill); border: 0; border-radius: 8px; padding: 4px 8px; width: 180px; }
.layout-name:focus { outline: 3px solid var(--accent); }
.chips-row { display: flex; gap: 6px; flex-wrap: wrap; }
.state {
  display: inline-flex; align-items: center; gap: 5px; border: 0; border-radius: 999px; padding: 6px 12px; cursor: pointer;
  background: var(--fill); color: inherit; font: inherit; font-size: 13px; white-space: nowrap;
}
.state.on { background: var(--accent); color: #fff; font-weight: 600; padding-left: 9px; }
.state:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.state .owner { color: var(--muted); font-size: 12px; }
.grow { flex: 1; }
.layout-actions { display: flex; gap: 4px; }
.link { border: 0; background: none; color: var(--accent); cursor: pointer; font: inherit; font-size: 13px; padding: 6px 8px; border-radius: 8px; white-space: nowrap; }
.link.danger { color: var(--danger); }
.link:focus-visible { outline: 3px solid var(--accent); }
.note { margin: 0 4px; }
.idle { margin-top: 10px; padding-top: 6px; border-top: 1px solid var(--line); display: flex; flex-direction: column; }
.idle :deep(.row) { padding-left: 0; padding-right: 0; }

/* phone and narrow windows: settings as a sheet from the bottom */
@media (max-width: 820px) {
  .wide-only { display: none; }
  .narrow-only { display: initial; }
  p.narrow-only { display: block; }
  .bar { padding: 8px 12px; gap: 6px; }
  .back { font-size: 26px; line-height: 1; padding: 0 8px 4px 2px; }
  .name { font-size: 17px; }
  .bar .btn { padding: 7px 12px; font-size: 15px; }
  .body { grid-template-columns: minmax(0, 1fr); padding: 12px 12px 120px; }
  .cat { flex-direction: column; gap: 6px; }
  .cat-name { padding-top: 0; width: auto; }
  .tpl-list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .tabs { gap: 6px; }
  .tab { width: auto; max-width: 160px; padding: 6px 12px; gap: 1px; border-radius: 10px; }
  .tab[aria-selected="true"] { padding: 5px 11px; }
  .tab-pic { display: none; }
  .tab-name { padding: 0; }
  .tab-states { font-size: 11px; padding: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tab.add { width: 44px; padding: 0; border-radius: 10px; }
  .tab.add span:last-child { display: none; }
  .states { padding: 10px; }
  .states-lead { width: 100%; }
  .grow { display: none; }
  .side {
    position: fixed; left: 0; right: 0; bottom: 0; top: auto; z-index: 20; max-height: 62vh;
    border-radius: 18px 18px 0 0; box-shadow: 0 -8px 30px rgba(0, 0, 0, 0.18);
    transform: translateY(100%); transition: transform 0.25s ease; padding-bottom: env(safe-area-inset-bottom);
  }
  .side.open { transform: none; }
  .side .sheet-tabs { display: flex; align-items: center; gap: 8px; padding: 8px 14px 4px; }
  .sheet-tabs .segmented { flex: 1; display: flex; }
  .sheet-tabs .segmented button { flex: 1; }
  .sheet-close { border: 0; background: var(--fill); color: inherit; width: 32px; height: 32px; border-radius: 50%; font-size: 20px; cursor: pointer; }
  .m-off { display: none !important; }
  .m-hint { padding: 0 18px 14px; margin: 0; }
  .layers-btn { display: block; margin: 0 0 4px -8px; font-weight: 600; }
  .side:not(.open) { visibility: hidden; transition: transform 0.25s ease, visibility 0s 0.25s; }
  .side::before {
    content: ""; display: block; width: 36px; height: 5px; border-radius: 3px; background: var(--fill); margin: 8px auto 0;
  }
  .toast { bottom: 16px; }
  .toast.high { bottom: calc(62vh + 12px); }
}
</style>
