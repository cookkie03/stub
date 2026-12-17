import { useEffect, useState } from 'react'
import { IconHeart, IconPlaylist } from './icons.jsx'

/**
 * A playlist's cover next to its name (#10). One component so size, corners and fallback stay the same everywhere.
 * The box is sized before the image arrives, so nothing shifts; a missing or broken image becomes a quiet icon
 * (a heart for Liked Songs). Decorative: the name beside it is the label, so it is hidden from assistive tech.
 */
export function PlaylistCover({ url, liked = false, size = 40 }) {
  const [broken, setBroken] = useState(false)
  useEffect(() => { setBroken(false) }, [url])
  const shown = url && !broken && !liked
  return <span className={`cover ${shown ? '' : 'empty'}`} style={{ '--cover': `${size}px` }} aria-hidden="true">
    {shown
      ? <img src={url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
      : liked ? <IconHeart size={Math.round(size * 0.5)} /> : <IconPlaylist size={Math.round(size * 0.5)} />}
  </span>
}
