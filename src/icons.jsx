// One stroke family for every icon: 24 grid, 2px round strokes, currentColor.
const Svg = ({ children, size = 24, ...rest }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...rest}>{children}</svg>
)

export const IconCheck = p => <Svg {...p}><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>
export const IconX = p => <Svg {...p}><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" /></Svg>
export const IconRewind = p => <Svg {...p}><path d="M4 12a8 8 0 1 0 2.4-5.7" /><path d="M4 4.5v4.2h4.2" /></Svg>
export const IconLater = p => <Svg {...p}><path d="M12 5v12" /><path d="M6.5 11.5L12 17l5.5-5.5" /><path d="M6 20h12" /></Svg>
export const IconShuffle = p => <Svg {...p}><path d="M2 18h1.97a4 4 0 0 0 3.3-1.7l5.45-8.6a4 4 0 0 1 3.3-1.7H22" /><path d="M2 6h1.97a4 4 0 0 1 3.6 2.2" /><path d="M22 18h-6.04a4 4 0 0 1-3.3-1.8l-.36-.45" /><path d="m18 2 4 4-4 4" /><path d="m18 14 4 4-4 4" /></Svg>
export const IconPlaylist = p => <Svg {...p}><path d="M4 7h11M4 12h11M4 17h6" /><path d="M19 15.5V7l-3 1" /><circle cx="17" cy="16.5" r="2.2" /></Svg>
export const IconHeart = p => <Svg {...p}><path d="M12 19.5s-7-4.3-7-9.6A3.9 3.9 0 0 1 12 7.6a3.9 3.9 0 0 1 7 2.3c0 5.3-7 9.6-7 9.6z" /></Svg>
export const IconHistory = p => <Svg {...p}><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></Svg>
export const IconUp = p => <Svg {...p}><path d="M12 19V6" /><path d="M6.5 11.5L12 6l5.5 5.5" /></Svg>
export const IconChevron = p => <Svg {...p}><path d="M7 10l5 5 5-5" /></Svg>
export const IconLeave = p => <Svg {...p}><path d="M9 5H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h3" /><path d="M14 8l4 4-4 4M18 12H9" /></Svg>
export const IconCopy = p => <Svg {...p}><rect x="8.5" y="8.5" width="11" height="11" rx="2" /><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5" /></Svg>
export const IconSound = p => <Svg {...p}><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" /><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" /></Svg>
export const IconMuted = p => <Svg {...p}><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" /><path d="M16 9.5l5 5M21 9.5l-5 5" /></Svg>
export const IconHeadphones = p => <Svg {...p}><path d="M4 15v-3a8 8 0 0 1 16 0v3" /><rect x="3.5" y="14" width="4" height="6" rx="1.5" /><rect x="16.5" y="14" width="4" height="6" rx="1.5" /></Svg>
export const IconInfo = p => <Svg {...p}><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5M12 7.8v.01" /></Svg>
export const IconSync = p => <Svg {...p}><path d="M19.5 9A8 8 0 0 0 5 8" /><path d="M4.5 4.5V8.5h4" /><path d="M4.5 15A8 8 0 0 0 19 16" /><path d="M19.5 19.5v-4h-4" /></Svg>
export const IconMore = p => <Svg {...p}><circle cx="5.5" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="18.5" cy="12" r="1.2" /></Svg>
export const IconSearch = p => <Svg {...p}><circle cx="10.5" cy="10.5" r="6" /><path d="M15 15l4.5 4.5" /></Svg>
export const IconSliders = p => <Svg {...p}><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></Svg>
export const IconLock = p => <Svg {...p}><rect x="5.5" y="11" width="13" height="8.5" rx="2" /><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3" /></Svg>
export const IconGear = p => <Svg {...p}><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" /><circle cx="12" cy="12" r="3" /></Svg>
export const IconGrip = p => <Svg {...p}><path d="M5 9h14M5 15h14" /></Svg>
export const IconNext = p => <Svg {...p}><path d="M10 7l5 5-5 5" /></Svg>
export const IconBack = p => <Svg {...p}><path d="M14 7l-5 5 5 5" /></Svg>
export const IconMinus = p => <Svg {...p}><path d="M6 12h12" /></Svg>
