// One-click updates (see app/plinth/updater.py). Shared state for the note at the top and the "Software" section.
import type { UpdateInfo } from '~/types'

let timer: ReturnType<typeof setTimeout> | null = null

export function useUpdate() {
  const info = useState<UpdateInfo | null>('update', () => null)
  const failure = useState<string | null>('update-failure', () => null)
  const waitingSince = useState<number | null>('update-wait', () => null)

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
  function poll(fromVersion?: string) {
    if (timer) clearTimeout(timer)
    timer = setTimeout(async () => {
      const wasRestarting = info.value?.job.state === 'restarting'
      const before = fromVersion ?? info.value?.version
      let reachable = true
      try {
        info.value = await $fetch<UpdateInfo>('/api/update')
      }
      catch {
        reachable = false
      }
      if (wasRestarting || waitingSince.value) {
        waitingSince.value ??= Date.now()
        const back = reachable && info.value && info.value.job.state !== 'restarting'
        if (back && (info.value!.version !== before || info.value!.last_result || info.value!.pending)) {
          waitingSince.value = null
          location.reload()
          return
        }
        if (Date.now() - waitingSince.value > 5 * 60_000) {
          waitingSince.value = null
          failure.value = tr('The stand does not answer. Please reload the page in a few minutes.')
          return
        }
        poll(before)
        return
      }
      if (busy.value) poll()
    }, 1000)
  }

  async function call(method: 'POST' | 'PATCH' | 'DELETE', url: string, body?: object) {
    try {
      info.value = await $fetch<UpdateInfo>(url, { method, body })
      failure.value = null
      if (busy.value) poll()
    }
    catch (e: any) {
      failure.value = e?.data?.error ?? tr('The stand is not responding.')
    }
  }

  const check = () => call('POST', '/api/update/check')
  const install = (version: string) => call('POST', '/api/update/install', { version })
  const rollback = () => call('POST', '/api/update/rollback')
  const setSetting = (key: 'beta' | 'auto_check', value: boolean) => call('PATCH', '/api/update/settings', { [key]: value })
  const dismiss = () => call('DELETE', '/api/update/result')

  return { info, failure, busy, load, poll, check, install, rollback, setSetting, dismiss }
}
