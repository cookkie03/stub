// What each GET answers, for the routes that declare it (backend/app/api/contract.py). Any other path answers `any`.
import type { components } from './api-types'

type Schemas = components['schemas']
export type TrackRow = Schemas['TrackRow']
export type TrackPage = Schemas['TrackPage']
export type TrackDetail = Schemas['TrackDetail']
export type FacetOptions = Schemas['FacetOptions']
export type Playlist = Schemas['Playlist']
export type Target = Schemas['Target']

type Kept<T> = T & { saved_at?: string }

export type AnswerOf<Path extends string> =
  Path extends `/api/tracks?${string}` ? Kept<TrackPage>
  : Path extends `/api/tracks/${string}/${string}` ? any
  : Path extends `/api/tracks/${string}` ? Kept<TrackDetail>
  : Path extends `/api/library/facets/${string}` ? Kept<FacetOptions>
  : Path extends '/api/playlists' ? Kept<Schemas['Playlists']>
  : Path extends '/api/targets' ? Kept<Schemas['Targets']>
  : any
