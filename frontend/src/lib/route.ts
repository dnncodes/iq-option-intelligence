import { useSyncExternalStore } from 'react'

// Two pages, addressed by the URL hash so the dev server and any static host need no rewrite
// rules, and the browser's back button works.
export type Route = 'dashboard' | 'history'

export const parseRoute = (hash: string): Route =>
  hash.replace(/^#\/?/, '').split(/[/?]/)[0] === 'history' ? 'history' : 'dashboard'

export const hrefFor = (route: Route): string => (route === 'history' ? '#/history' : '#/')

function subscribe(onChange: () => void): () => void {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

export const useRoute = (): Route =>
  useSyncExternalStore(subscribe, () => parseRoute(window.location.hash), () => 'dashboard')
