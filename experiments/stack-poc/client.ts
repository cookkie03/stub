// The generic of hc<App>() has no JSDoc spelling, so a JavaScript frontend needs this one TypeScript module.
import { hc } from 'hono/client'
import type { App } from './server.ts'

export const client = hc<App>('/')
