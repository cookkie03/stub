// What TypeScript cannot know about this code by itself. Types only: nothing here reaches the bundle.
import 'react'

declare module 'react' {
  interface CSSProperties {
    [custom: `--${string}`]: string | number | undefined
  }
}

declare global {
  /** Filled in by the build (vite.config.js). */
  const __FILES__: string[]

  interface URLSearchParams {
    set(name: string, value: string | number): void
  }
}
