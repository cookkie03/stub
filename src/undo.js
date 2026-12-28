import { useEffect, useRef } from 'react'

const UNDONE = 'stub:undone'

/** A toast that says what changed and takes it back. `revert` writes the previous value to the server.
    It still works after the screen that made the change is gone: whatever is on screen then reads the server again. */
export function undoable(notify, message, revert, done = 'Undone', failed = 'Not undone') {
  notify(message, 'info', { label: 'Undo', run: async () => {
    try { await revert(); notify(done) } catch (err) { notify(`${failed}. ${err.message}`, 'error') }
    window.dispatchEvent(new Event(UNDONE))
  } })
}

/** Read again what an Undo may have changed, or failed to. `reload` should stay quiet: the Undo already said how it went. */
export function useReloadOnUndo(reload) {
  const latest = useRef(reload)
  latest.current = reload
  useEffect(() => {
    const run = () => latest.current()
    window.addEventListener(UNDONE, run)
    return () => window.removeEventListener(UNDONE, run)
  }, [])
}
