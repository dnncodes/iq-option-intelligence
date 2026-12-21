import { useEffect, useRef, useState } from 'react'

interface State<T> { key: string; data: T | null; error: string | null }

// Loads now and then every `intervalMs`. `key` names what is being loaded (asset, page, ...):
// data from a different key is never returned, so a selection change cannot show the previous
// selection's numbers. A failed poll clears the data and reports the error, rather than leaving
// old numbers on screen under an error message.
export function usePoll<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key: string,
  intervalMs: number,
): { data: T | null; error: string | null } {
  const [state, setState] = useState<State<T>>({ key, data: null, error: null })
  const loadRef = useRef(load)
  // Keep the latest loader without restarting the timer each render. Declared before the polling
  // effect so it is current when the first request is made.
  useEffect(() => { loadRef.current = load })

  useEffect(() => {
    let cancelled = false
    const run = () => {
      const controller = new AbortController()
      loadRef.current(controller.signal)
        .then((data) => { if (!cancelled) setState({ key, data, error: null }) })
        .catch((e: unknown) => {
          if (cancelled || controller.signal.aborted) return
          setState({ key, data: null, error: e instanceof Error ? e.message : String(e) })
        })
      return controller
    }
    let active = run()
    const timer = window.setInterval(() => { active.abort(); active = run() }, intervalMs)
    return () => { cancelled = true; window.clearInterval(timer); active.abort() }
  }, [key, intervalMs])

  return state.key === key ? { data: state.data, error: state.error } : { data: null, error: null }
}
