// Invented playlists, artists and tracks for the Sets prototype (issue #15). Nothing here is real data.
const HUES = [['#FF5A1F', '#121212'], ['#2B47FF', '#FFFFFF'], ['#B9E22E', '#121212'], ['#D02A77', '#FFFFFF'], ['#0B7F79', '#FFFFFF'], ['#FFC21A', '#121212']]

// x and y stand in for the sound embedding; the rest is what the audio analysis measures.
const PLAYLISTS = [
  { id: 'peak', name: 'Peak hour', hue: 0, x: 0.85, y: 0.35, bpm: 130, level: 0.85, genres: ['Techno', 'Tech house'] },
  { id: 'tide', name: 'Low tide', hue: 1, x: 0.15, y: 0.3, bpm: 104, level: 0.18, genres: ['Downtempo', 'Ambient house'] },
  { id: 'bus', name: 'Night bus', hue: 2, x: 0.5, y: 0.25, bpm: 124, level: 0.5, genres: ['Deep house', 'Melodic house'] },
  { id: 'warm', name: 'Warm-up', hue: 3, x: 0.42, y: 0.5, bpm: 121, level: 0.4, genres: ['Deep house', 'Minimal'] },
  { id: 'disco', name: 'Kitchen disco', hue: 4, x: 0.6, y: 0.85, bpm: 117, level: 0.66, genres: ['Nu disco', 'Funky house'] },
  { id: 'drive', name: 'Long drive', hue: 5, x: 0.28, y: 0.7, bpm: 110, level: 0.45, genres: ['Indie dance', 'Synth-pop'] },
]
const ARTISTS = ['Mira Holt', 'The Lower Decks', 'Osei & Lind', 'Paloma Reyes', 'Kite Season', 'DJ Verbena', 'Halfway House Band', 'Tomas Wren', 'Saffron Yard', 'Ines Okafor', 'Cold Pantry', 'Ruta & the Tide', 'Pale Motor', 'Anselm Fry', 'Nadia Voss', 'Third Rail Choir']
const A = 'Copper,Slow,Northbound,Velvet,Blue,Second,Static,Last,Open,Signal,Tin,Amber,Silver,Night,Loose,Echo,Green,Paper,Side,Hollow'.split(',')
const Z = 'Wire,Elevator,Lights,Harbour,Tram,Window,Weather,Garden,Thread,Market,Change,Fern,Season,Boats,Quarry,Lantern,Machines,Kiosk'.split(',')
const MOODS = [['dreamy', 'chill'], ['hypnotic', 'warm'], ['groovy', 'dark'], ['euphoric', 'driving']]

let seed = 11
const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647
const near = (v, spread, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v + (rnd() + rnd() - 1) * spread))
const TRACKS = []
for (let i = 0; i < 180; i++) {
  const p = PLAYLISTS[i % 6], level = near(p.level, 0.4)
  TRACKS.push({
    id: i, title: `${A[(i * 7) % 20]} ${Z[(i * 5 + Math.floor(i / 20)) % 18]}`, artist: ARTISTS[Math.floor(rnd() * 16)], home: p.id, also: rnd() < 0.2 ? PLAYLISTS[(i + 2) % 6].id : null,
    x: near(p.x, 0.22), y: near(p.y, 0.22), bpm: Math.round(near(p.bpm, 11, 70, 180) * 10) / 10, num: 1 + Math.floor(rnd() * 12), mode: rnd() < 0.7 ? 'A' : 'B', sure: rnd() > 0.15,
    level, genre: p.genres[rnd() < 0.65 ? 0 : 1], mood: MOODS[Math.min(3, Math.floor(level * 4))][rnd() < 0.5 ? 0 : 1], ms: 185000 + Math.round(rnd() * 170) * 1000,
    voice: rnd() < 0.45, heard: i % 19 !== 4, // a few were never analyzed
  })
}
