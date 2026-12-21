// One-click updates (see app/plinth/updater.py). Shared state for the note at the top and the "Software" section.
import type { UpdateInfo } from '~/types'

let timer: ReturnType<typeof setTimeout> | null = null

export function useUpdate() {
  const info = useState<UpdateInfo | null>('update', () => null)
  const failure = useState<string | null>('update-failure', () => null)
  const waitingSince = useState<number | null>('update-wait', () => null)
  const switchFrom = useState<string | null>('update-from', () => null)
  const wentDown = useState<boolean>('update-down', () => false)

  const busy = computed(() => !!info.value?.pending
    || ['checking', 'downloading', 'installing', 'restarting'].includes(info.value?.job.state ?? 'idle'))

  async function load() {
    try {
      info.value = await $fetch<UpdateInfo>('/api/update')
      failure.value = null
    }
    catch {
      // normal during the restart; otherwise the last state stays
    }
  }

  // Ask regularly while something is running. After the restart reload the page,
  // because the new version also brings a new web interface.
  // switchFrom: version before "Update now"/"Switch back"; wentDown: the stand was unreachable in between.
  // Reload as soon as it answers again with another version – or after it was down at all (failed update,
  // same version again). Not only after seeing "restarting": the app can stop between two requests.
  function poll() {
    if (timer) clearTimeout(timer)
    timer = setTimeout(async () => {
      let reachable = true
      try {
        info.value = await $fetch<UpdateInfo>('/api/update')
      }
      catch {
        reachable = false
      }
      const from = switchFrom.value
      if (from) {
        const state = info.value?.job.state ?? 'idle'
        if (!reachable) {
          wentDown.value = true
          waitingSince.value ??= Date.now()
        }
        else if (info.value!.version !== from || (wentDown.value && !['restarting', 'downloading', 'installing'].includes(state))) {
          switchFrom.value = null
          wentDown.value = false
          waitingSince.value = null
          location.reload()
          return
        }
        else if (state === 'idle' || state === 'error') {
          switchFrom.value = null            // nothing was switched (error, already current)
          waitingSince.value = null
          if (busy.value) poll()
          return
        }
        if (waitingSince.value && Date.now() - waitingSince.value > 5 * 60_000) {
          switchFrom.value = null
          waitingSince.value = null
          failure.value = tr('The stand does not answer. Please reload the page in a few minutes.')
          return
        }
        poll()
        return
      }
      if (busy.value) poll()
    }, 1000)
  }

  async function call(method: 'POST' | 'PATCH' | 'DELETE', url: string, body?: object, switching = false) {
    if (switching && info.value) {
      switchFrom.value = info.value.version
      wentDown.value = false
    }
    try {
      info.value = await $fetch<UpdateInfo>(url, { method, body })
      failure.value = null
      if (busy.value) poll()
    }
    catch (e: any) {
      if (switching)
        switchFrom.value = null
      failure.value = e?.data?.error ?? tr('The stand is not responding.')
    }
  }

  const check = () => call('POST', '/api/update/check')
  const install = (version: string) => call('POST', '/api/update/install', { version }, true)
  const rollback = () => call('POST', '/api/update/rollback', undefined, true)
  const setSetting = (key: 'beta' | 'auto_check', value: boolean) => call('PATCH', '/api/update/settings', { [key]: value })
  const dismiss = () => call('DELETE', '/api/update/result')

  return { info, failure, busy, load, poll, check, install, rollback, setSetting, dismiss }
}
