import { animate, motion, useMotionValue, useReducedMotion, useTransform } from 'motion/react'
import { useCallback, useEffect, useRef } from 'react'
import { IconX } from '../icons.jsx'

// Bottom sheet on a native <dialog>: focus trap, Escape and inert page come from the platform.
// Motion only does the physics: the panel follows the finger 1:1, the backdrop is derived from the
// same value, and release hands over to a spring seeded with the gesture's velocity.
/** @type {import('motion/react').Easing} */
const SHEET_EASE = [0.32, 0.72, 0, 1]

export default function Sheet({ open, onClose, label, children, className = '' }) {
  const dialogRef = useRef(null)
  const panelRef = useRef(null)
  const y = useMotionValue(0)
  const reduce = useReducedMotion()
  const height = () => panelRef.current?.offsetHeight || 600
  const backdrop = useTransform(y, v => Math.max(0, 1 - v / height()) * 0.42)
  const closing = useRef(false)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      closing.current = false
      dialog.showModal()
      y.set(reduce ? 0 : height())
      animate(y, 0, reduce ? { duration: 0 } : { duration: 0.5, ease: SHEET_EASE })
    }
  }, [open, reduce, y])

  // `quick` is for the keyboard: Escape answers at once. A dragged sheet leaves with the finger's speed.
  const close = useCallback((velocity = 0, quick = false) => {
    if (closing.current) return
    closing.current = true
    const done = () => { dialogRef.current?.close(); onClose() }
    if (reduce) { done(); return }
    animate(y, height(), velocity ? { type: 'spring', duration: 0.3, bounce: 0, velocity, onComplete: done }
      : { duration: quick ? 0.12 : 0.25, ease: SHEET_EASE, onComplete: done })
  }, [onClose, reduce, y])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return undefined
    const onCancel = e => { e.preventDefault(); close(0, true) }
    dialog.addEventListener('cancel', onCancel)
    return () => dialog.removeEventListener('cancel', onCancel)
  }, [close])

  useEffect(() => { if (!open && dialogRef.current?.open) dialogRef.current.close() }, [open])

  return <dialog ref={dialogRef} className={`sheet ${className}`} aria-label={label}
    onMouseDown={e => { if (e.target === e.currentTarget) close() }}>
    <motion.div className="sheet-backdrop" style={{ opacity: backdrop }} aria-hidden="true" onClick={() => close()} />
    <motion.div ref={panelRef} className="sheet-panel" style={{ y }}>
      <SheetHandle y={y} onRelease={(offset, velocity) => {
        if (offset > height() * 0.3 || velocity > 500) close(velocity)
        else animate(y, 0, { type: 'spring', duration: 0.35, bounce: 0.15, velocity })
      }} />
      {open ? (typeof children === 'function' ? children(close) : children) : null}
      {/* Last in the DOM: opening a sheet keeps the focus on its content, not on the way out. */}
      <button type="button" className="sheet-close" aria-label="Dismiss" onClick={e => close(0, e.detail === 0)}><IconX size={18} /></button>
    </motion.div>
  </dialog>
}

// The grab zone: only the handle strip starts a drag, so lists inside the sheet still scroll.
function SheetHandle({ y, onRelease }) {
  const start = useRef(null)
  return <div className="sheet-handle" aria-hidden="true"
    onPointerDown={e => {
      e.currentTarget.setPointerCapture(e.pointerId)
      y.stop()  // still opening or snapping back: the finger takes over from where the sheet is
      start.current = { y0: e.clientY, base: y.get(), t: performance.now(), last: e.clientY, lt: performance.now(), v: 0 }
    }}
    onPointerMove={e => {
      const s = start.current
      if (!s) return
      const d = e.clientY - s.y0
      y.set(Math.max(s.base + d, (s.base + d) * 0.08)) // rubber-band upward
      const now = performance.now()
      s.v = ((e.clientY - s.last) / Math.max(1, now - s.lt)) * 1000
      s.last = e.clientY
      s.lt = now
    }}
    onPointerUp={e => {
      const s = start.current
      start.current = null
      if (s) onRelease(e.clientY - s.y0, s.v)
    }}
    onPointerCancel={() => { start.current = null; onRelease(0, 0) }}>
    <span />
  </div>
}
