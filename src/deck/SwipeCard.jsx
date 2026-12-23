import { animate, motion, useDragControls, useMotionValue, useReducedMotion, useTransform } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { fmt } from '../api.js'
import { IconCheck, IconCopy, IconInfo, IconLeave, IconMore, IconSound, IconMuted, IconUp } from '../icons.jsx'

// Thresholds: a decision lands on distance OR velocity, so a short flick counts as much as a long drag.
const COMMIT_X = 0.36      // share of card width
const COMMIT_UP = 110      // px
const COMMIT_DOWN = 140    // px
const FLICK = 650          // px/s

const clamp01 = v => Math.min(1, Math.max(0, v))

/** @param {{ band: any, snapped?: boolean }} props */
function BandText({ band, snapped }) {
  return <>
    <span className="band-label">{snapped ? <IconCheck size={22} /> : null}
      <span className="band-text">{band.note ? <small>{band.note}</small> : null}<b>{band.name || 'Pick a Target'}</b></span></span>
    <span className="band-fit num">{fmt.fit(band.fit)}</span>
  </>
}

function Artwork({ src }) {
  const [failed, setFailed] = useState(false)
  if (!src || failed) return <div className="card-art-empty" aria-hidden="true" />
  return <img src={src} alt="" draggable="false" onError={() => setFailed(true)} />
}

/* The Inbox this card comes from, and whether the apply takes the track out of there (D041, D053). Tap flips move/copy
   for this card alone. */
export function FromInbox({ source, onToggle, interactive = true }) {
  if (!source) return null
  if (!source.editable) return <span className="from" title="Not your playlist: Spotify only lets Stub copy from it">From {source.name}</span>
  const label = `${source.moves ? 'Leaves' : 'Stays in'} ${source.name}`
  if (!interactive) return <span className="from">{label}</span>
  return <button type="button" data-nodrag className={`from toggle-from ${source.moves ? 'moves' : 'copies'}`} onClick={onToggle} aria-pressed={!source.moves}
    aria-label={source.moves ? `${label} on apply. Tap to keep a copy there` : `${label} on apply. Tap to move it out`}>
    {source.moves ? <IconLeave size={15} /> : <IconCopy size={15} />}<span>{label}</span></button>
}

const soundLabel = snippet => {
  if (!snippet?.auto) return 'Sound off. Turn it on for every card'
  if (snippet.status === 'paused') return 'Play the snippet'
  return 'Sound on. Mute every card'
}

/**
 * What a card shows. Only the top one is `interactive` and needs the handlers.
 * @param {{ item: any, band: any, alternatives: any[], clip: any, voidOpacity?: any, upOpacity?: any, downOpacity?: any,
 *   onListen?: any, onDetails?: any, onSendTo?: any, onMore?: any, onKeep?: any, snippet?: any, interactive?: boolean }} props
 */
export function CardFace({ item, band, alternatives, clip, voidOpacity, upOpacity, downOpacity,
  onListen, onDetails, onSendTo, onMore, onKeep, snippet, interactive = true }) {
  const live = snippet?.auto && snippet.status !== 'unavailable' && snippet.status !== 'off'
  const on = !!snippet?.auto
  return <>
    <div className="card-art">
      <Artwork src={item.album_artwork_url} />
      {interactive && <button type="button" data-nodrag onClick={onListen} aria-pressed={on} aria-label={soundLabel(snippet)}
        className={`listen ${on ? 'on' : ''} ${live ? `snip ${snippet.status}` : ''}`}
        style={live ? { '--p': `${Math.round(snippet.progress * 360)}deg` } : undefined}>
        {on ? <IconSound size={20} /> : <IconMuted size={20} />}</button>}
      {upOpacity && <motion.div className="hint hint-up" style={{ opacity: upOpacity }} aria-hidden="true"><IconUp size={18} />Another Target</motion.div>}
      {downOpacity && <motion.div className="hint hint-down" style={{ opacity: downOpacity }} aria-hidden="true">Later</motion.div>}
      {voidOpacity && <motion.span className="void" style={{ opacity: voidOpacity }} aria-hidden="true">Rejected</motion.span>}
    </div>

    <div className="band" style={{ '--hue': band.bg, '--hue-ink': band.ink }}>
      <BandText band={band} />
      <motion.div className="band-fill" style={{ clipPath: clip }} aria-hidden="true"><BandText band={band} snapped /></motion.div>
    </div>

    <div className="card-meta">
      <h1>{item.title}</h1>
      {interactive && <button type="button" data-nodrag className="why-open" onClick={onDetails} aria-label="Track details (I)" title="Why this Target, tags and loudness"><IconInfo size={20} /></button>}
      <p className="artist">{item.artists}</p>
      <p className="specs num">
        <span>{item.bpm ? Math.round(item.bpm) : '—'}<small>bpm</small></span>
        <span>{item.camelot_key || '—'}</span>
        <span>{fmt.duration(item.duration_ms)}</span>
        {item.kind === 'review' && item.target_playlist_id === item.source_playlist_id ? <span className="from">Nothing changes</span>
          : <FromInbox source={item.source} onToggle={onKeep} interactive={interactive} />}
      </p>
    </div>

    {interactive && alternatives.length > 0 && <div className="alts" data-nodrag>
      {alternatives.map(a => <button type="button" key={a.id} className={`alt ${a.keep ? 'keep' : ''}`} style={{ '--hue': a.bg, '--hue-ink': a.ink }}
        onClick={() => onSendTo(a.id)} aria-label={`${a.keep ? 'Keep in' : 'Send to'} ${a.name}, fit ${fmt.fit(a.fit)}`}>
        <i aria-hidden="true" /><span className="alt-text"><span className="alt-name">{a.keep ? 'Keep here' : a.name}</span><span className="alt-fit num">{fmt.fit(a.fit)}</span></span>
      </button>)}
      <button type="button" className="alt more" onClick={onMore} aria-label="All Targets"><IconMore size={20} /></button>
    </div>}
  </>
}

export function SwipeCard({ item, band, alternatives, x, y, onCommit, onDetails, onListen, onSendTo, onMore, onKeep, snippet, enterFrom, promoted }) {
  const ref = useRef(null)
  const controls = useDragControls()
  const reduce = useReducedMotion()
  const scale = useMotionValue(1)
  const width = () => ref.current?.offsetWidth || 360
  const rotate = useTransform(x, v => (reduce ? 0 : (v / width()) * 10))
  const clip = useTransform(x, v => `inset(0 ${(1 - clamp01(v / (width() * COMMIT_X))) * 100}% 0 0)`)
  const voidOpacity = useTransform(x, v => clamp01(-v / (width() * COMMIT_X)))
  const upOpacity = useTransform(y, v => clamp01(-v / COMMIT_UP))
  const downOpacity = useTransform(y, v => clamp01(v / COMMIT_DOWN))
  const tap = useRef(null)

  useEffect(() => {
    if (enterFrom && !reduce) {
      x.set(enterFrom === 'left' ? -width() * 1.3 : enterFrom === 'right' ? width() * 1.3 : 0)
      y.set(enterFrom === 'down' ? 420 : 0)
      animate(x, 0, { type: 'spring', duration: 0.45, bounce: 0.12 })
      animate(y, 0, { type: 'spring', duration: 0.45, bounce: 0.12 })
    } else {
      // The card that was underneath takes over: it grows from wherever the drag had left it, so nothing jumps.
      const rest = promoted && !reduce ? 1 - clamp01(Math.max(Math.abs(x.get()), Math.abs(y.get())) / 220) : 0
      x.set(0)
      y.set(0)
      if (rest) {
        /** @type {import('motion/react').ValueAnimationTransition} */
        const grow = { duration: 0.2, ease: [0.23, 1, 0.32, 1] }
        scale.set(1 - rest * 0.06)
        y.set(rest * (14 - (ref.current?.offsetHeight || 0) * 0.03))  // this one scales from its centre, the one underneath from its top
        animate(scale, 1, grow)
        animate(y, 0, grow)
      }
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- mount only: one card, one entrance

  const settle = (vx = 0, vy = 0) => {
    animate(x, 0, { type: 'spring', duration: 0.35, bounce: reduce ? 0 : 0.2, velocity: vx })
    animate(y, 0, { type: 'spring', duration: 0.35, bounce: reduce ? 0 : 0.2, velocity: vy })
  }

  return <motion.article ref={ref} className="card top" style={{ x, y, rotate, scale }}
    drag dragControls={controls} dragListener={false} dragDirectionLock dragMomentum={false}
    onPointerDown={e => {
      if (/** @type {Element} */ (e.target).closest('[data-nodrag]')) return
      tap.current = { x: e.clientX, y: e.clientY, t: performance.now() }
      controls.start(e)
    }}
    onPointerUp={e => {
      const t = tap.current
      tap.current = null
      if (t && Math.hypot(e.clientX - t.x, e.clientY - t.y) < 6 && performance.now() - t.t < 350) onDetails()
    }}
    onDragEnd={(_, info) => {
      const { offset: o, velocity: v } = info
      const horizontal = Math.abs(o.x) > Math.abs(o.y)
      if (horizontal && (o.x > width() * COMMIT_X || v.x > FLICK)) onCommit('right', v)
      else if (horizontal && (o.x < -width() * COMMIT_X || v.x < -FLICK)) onCommit('left', v)
      else if (!horizontal && (o.y < -COMMIT_UP || v.y < -FLICK)) { settle(v.x, v.y); onCommit('up', v) }
      else if (!horizontal && (o.y > COMMIT_DOWN || v.y > FLICK)) onCommit('down', v)
      else settle(v.x, v.y)
    }}
    aria-roledescription="track card"
    aria-label={`${item.title}, ${item.artists}. Proposed: ${band.name || 'none'}${band.note ? `, ${band.note}` : ''}`}>
    <CardFace item={item} band={band} alternatives={alternatives} clip={clip} voidOpacity={voidOpacity}
      upOpacity={upOpacity} downOpacity={downOpacity} onListen={onListen} onDetails={onDetails} onSendTo={onSendTo} onMore={onMore} onKeep={onKeep} snippet={snippet} />
  </motion.article>
}

// A decided card keeps flying on its own while the next one is already live under the thumb.
export function LeavingCard({ item, band, from, dir, velocity, land, onDone }) {
  const ref = useRef(null)
  const x = useMotionValue(from.x)
  const y = useMotionValue(from.y)
  const scale = useMotionValue(1)
  const reduce = useReducedMotion()
  const rotate = useTransform(x, v => (reduce ? 0 : (v / (ref.current?.offsetWidth || 360)) * 10))
  const clip = dir === 'right' ? 'inset(0 0% 0 0)' : 'inset(0 100% 0 0)'
  const voidOpacity = useMotionValue(dir === 'left' ? 1 : 0)
  const opacity = useMotionValue(1)

  useEffect(() => {
    const el = ref.current
    const w = (el?.offsetWidth || 360) * 1.7
    if (reduce) { animate(opacity, 0, { duration: 0.18, onComplete: onDone }); return }
    /** @type {import('motion/react').ValueAnimationTransition} */
    const spring = { type: 'spring', duration: 0.5, bounce: 0 }
    if (dir === 'right' && land && el) {
      // Approved: the card is checked in, it flies into the stub pile and becomes one more stub.
      const r = el.getBoundingClientRect()
      const cx = r.left - from.x + r.width / 2, cy = r.top - from.y + r.height / 2
      /** @type {import('motion/react').ValueAnimationTransition} */
      const fly = { type: 'spring', duration: 0.55, bounce: 0 }
      animate(x, land.x - cx, { ...fly, velocity: velocity.x })
      animate(y, land.y - cy, { ...fly, velocity: velocity.y })
      animate(scale, 0.08, fly)
      animate(opacity, 0, { duration: 0.2, delay: 0.32, onComplete: onDone })
    } else if (dir === 'down') {
      animate(y, 900, { ...spring, velocity: Math.max(velocity.y, 800), onComplete: onDone })
    } else {
      const sign = dir === 'right' ? 1 : -1
      animate(x, sign * w, { ...spring, velocity: velocity.x || sign * 900, onComplete: onDone })
      animate(y, from.y + velocity.y * 0.12, spring)
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- fire and forget

  return <motion.article ref={ref} className="card leaving" style={{ x, y, rotate, scale, opacity }} aria-hidden="true">
    <CardFace item={item} band={band} alternatives={[]} clip={clip} voidOpacity={voidOpacity} interactive={false} />
  </motion.article>
}

// The card underneath grows toward full size as the top card is dragged away: one value, linked.
export function NextCard({ item, band, x, y }) {
  const progress = useTransform([x, y], ([vx, vy]) => clamp01(Math.max(Math.abs(vx) / 220, Math.abs(vy) / 220)))
  const scale = useTransform(progress, p => 0.94 + p * 0.06)
  const lift = useTransform(progress, p => 14 * (1 - p))
  return <motion.article className="card next" style={{ scale, y: lift }} aria-hidden="true">
    <CardFace item={item} band={band} alternatives={[]} clip="inset(0 100% 0 0)" interactive={false} />
  </motion.article>
}
