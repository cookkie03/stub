// One stroke family for every icon: 24 grid, 2px round strokes, currentColor.
const Svg = ({ children, size = 24, ...rest }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...rest}>{children}</svg>
)

export const IconCheck = p => <Svg {...p}><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>
export const IconX = p => <Svg {...p}><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" /></Svg>
export const IconRewind = p => <Svg {...p}><path d="M4 12a8 8 0 1 0 2.4-5.7" /><path d="M4 4.5v4.2h4.2" /></Svg>
export const IconLater = p => <Svg {...p}><path d="M12 5v12" /><path d="M6.5 11.5L12 17l5.5-5.5" /><path d="M6 20h12" /></Svg>
export const IconUp = p => <Svg {...p}><path d="M12 19V6" /><path d="M6.5 11.5L12 6l5.5 5.5" /></Svg>
export const IconChevron = p => <Svg {...p}><path d="M7 10l5 5 5-5" /></Svg>
export const IconHeadphones = p => <Svg {...p}><path d="M4 15v-3a8 8 0 0 1 16 0v3" /><rect x="3.5" y="14" width="4" height="6" rx="1.5" /><rect x="16.5" y="14" width="4" height="6" rx="1.5" /></Svg>
export const IconInfo = p => <Svg {...p}><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5M12 7.8v.01" /></Svg>
export const IconSync = p => <Svg {...p}><path d="M19.5 9A8 8 0 0 0 5 8" /><path d="M4.5 4.5V8.5h4" /><path d="M4.5 15A8 8 0 0 0 19 16" /><path d="M19.5 19.5v-4h-4" /></Svg>
export const IconMore = p => <Svg {...p}><circle cx="5.5" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="18.5" cy="12" r="1.2" /></Svg>
