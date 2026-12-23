// Who a key press belongs to, shared by the screens with single-key shortcuts.
export const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)

const CONTROL = 'button, a[href], summary'
// A button reached with a click or a tap keeps the focus, but nobody is aiming at it with the keyboard.
// (:focus-visible cannot tell: browsers turn it on at the next key press.)
let clicked = null
window.addEventListener('click', e => { if (e.detail > 0) clicked = /** @type {Element} */ (e.target).closest?.(CONTROL) }, true)
window.addEventListener('focusout', e => { if (e.target === clicked) clicked = null }, true)

// Enter and Space belong to the button or link the keyboard is on. After a click the shortcuts still answer: Space must
// be the sound, not that button again.
export function pressesFocused(e) {
  if (e.key !== 'Enter' && e.key !== ' ') return false
  const control = e.target.closest?.(CONTROL)
  return Boolean(control) && control !== clicked
}
