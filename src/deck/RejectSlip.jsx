import { IconCopy, IconLeave, IconX } from '../icons.jsx'

/* After a rejection: what it covers, prefilled from Settings and changed here for this one only (D055).
   It never asks: the decision is already made, and the next one puts the slip away. */
export default function RejectSlip({ item, target, scope, removes, onScope, onSource, onClose, children }) {
  const { name, editable } = item.source
  const track = scope === 'track'
  return <div className="slip" role="group" aria-label={`Rejected: ${item.title}`}>
    <p className="slip-what"><span>Rejected</span> <b>{item.title}</b> <span>from {name}{target ? ` for ${target}` : ''}</span></p>
    {children}
    <button type="button" className="slip-close" onClick={onClose} aria-label="Close"><IconX size={16} /></button>
    <div className="slip-picks">
      <button type="button" className={`slip-pick ${track ? 'on' : ''}`} aria-pressed={track} onClick={onScope}
        aria-label={track ? 'The whole track is ignored. Tap to reject this match only' : 'Only this match is rejected. Tap to ignore the whole track'}>
        <span>{track ? 'Track ignored' : 'This match only'}</span></button>
      {editable ? <button type="button" className={`slip-pick ${removes ? 'on' : ''}`} aria-pressed={removes} onClick={onSource}
        aria-label={removes ? `Leaves ${name} on apply. Tap to keep it there` : `Stays in ${name}. Tap to take it out on apply`}>
        {removes ? <IconLeave size={15} /> : <IconCopy size={15} />}<span>{removes ? 'Leaves' : 'Stays in'} {name}</span></button>
        : <span className="slip-fixed" title="Spotify does not let Stub remove tracks from a playlist that is not yours">Stays: not your playlist</span>}
    </div>
  </div>
}
