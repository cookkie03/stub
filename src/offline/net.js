import { useSyncExternalStore } from 'react'

// Whether Stub can be reached. The browser only knows about the network: a phone with signal but outside the tailnet is
// "online" and still cannot reach the server, so what counts is whether the last request got an answer.

const bus = new EventTarget()
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }))
export function on(name, fn) {
  const heard = e => fn(e.detail)
  bus.addEventListener(name, heard)
  return () => bus.removeEventListener(name, heard)
}

export let net = { up: navigator.onLine, savedAt: null }  // savedAt: how old the answers on screen are, while offline
const set = next => { net = { ...net, ...next }; emit('net', net) }
export function reach(up) {
  if (up !== net.up) set(up ? { up, savedAt: null } : { up })
}
export function showing(savedAt) {
  if (!net.up && (!net.savedAt || savedAt < net.savedAt)) set({ savedAt })
}
window.addEventListener('offline', () => reach(false))

export const useNet = () => useSyncExternalStore(fn => on('net', fn), () => net)
