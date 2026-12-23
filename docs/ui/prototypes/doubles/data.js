// Invented playlists, artists and tracks for the Doubles prototype (issue #14). Nothing here is real data.
// Each recording lists its copies: [playlist, position, added, version?]. A version overrides album, title or length.
const HUES = [['#FF5A1F', '#121212'], ['#2B47FF', '#FFFFFF'], ['#B9E22E', '#121212'], ['#D02A77', '#FFFFFF'], ['#0B7F79', '#FFFFFF'], ['#FFC21A', '#121212']]

const PLAYLISTS = [
  { id: 'peak', name: 'Peak hour', role: 'target', total: 412, hue: 0, scope: 'clean' },
  { id: 'tide', name: 'Low tide', role: 'target', total: 268, hue: 1, scope: 'clean' },
  { id: 'bus', name: 'Night bus', role: 'target', total: 531, hue: 2, scope: 'clean' },
  { id: 'warm', name: 'Warm-up', role: 'target', total: 189, hue: 3, scope: 'clean' },
  { id: 'disco', name: 'Kitchen disco', role: 'target', total: 344, hue: 4, scope: 'clean' },
  { id: 'drive', name: 'Long drive', role: 'target', total: 226, hue: 5, scope: 'clean' },
  { id: 'liked', name: 'Liked Songs', role: 'inbox', total: 640, scope: 'skip' },
  { id: 'inbox', name: 'To sort', role: 'inbox', total: 73, scope: 'skip' },
  { id: 'summer', name: 'Old summer', role: 'archive', total: 118, scope: 'skip' },
  { id: 'friday', name: 'Friday finds', role: 'inbox', total: 60, owner: 'Noor', readOnly: true, scope: 'skip' },
]

const ARTISTS = ['Mira Holt', 'The Lower Decks', 'Osei & Lind', 'Paloma Reyes', 'Kite Season', 'DJ Verbena', 'Halfway House Band', 'Tomas Wren', 'Saffron Yard', 'Ines Okafor']
const ALBUMS = ['Salt Rooms', 'Second Shift', 'Corner Light', 'Postcards EP', 'Tall Grass', 'Warehouse Notes']
const TITLES = ('Copper Wire|Slow Elevator|Northbound|Your Side of the Street|Marble Run|Velvet Rope|Blue Kiosk|Halogen|Ferry Lights|Second Wind|Parallel Lines Apart|Orchard Road|' +
  'Static Bloom|Last Tram Home|Terracotta|Small Hours|Open Window|Signal Fire|Tin Roof|Undertow|Cassette Weather|Pocket Radio|Amber Room|Carousel|Hold the Door|Rooftop Garden|' +
  'Long Division|Silver Thread|Night Market|Overcast|Loose Change|Backseat View|Echo Park Lane|Fault Line|Green Room|Handwritten|Island Time|Juniper|Kerosene|Lighthouse Keeper|' +
  'Midnight Laundry|Neon Fern|Off Season|Paper Boats|Quarry|Rain Check|Side Door|Tidal|Upstairs|Vacant Lot').split('|')

const DATES = ['12 Mar 2021', '4 Sep 2021', '27 Jan 2022', '8 Jun 2022', '19 Nov 2022', '2 Apr 2023', '30 Aug 2023', '11 Feb 2024', '6 Oct 2024', '23 May 2025']
let seed = 7
const pick = list => list[(seed = (seed * 48271) % 2147483647) % list.length]
const pos = p => 1 + (seed = (seed * 48271) % 2147483647) % PLAYLISTS.find(x => x.id === p).total

// The cases worth looking at closely, one of each kind.
const RECORDINGS = [
  { title: 'Glass Harbour', artist: 'Mira Holt', album: 'Salt Rooms', ms: 254000, match: 'track', why: 'The Spotify ID is identical', copies: [['bus', 14, '4 Sep 2021'], ['tide', 201, '11 Feb 2024']],
    others: 'Glass Harbour (Live at the Depot), in Long drive' },
  { title: 'Paper Lanterns', artist: 'Osei & Lind', album: 'Corner Light', ms: 221000, match: 'recording', why: 'The recording code (ISRC) and the length match, the release differs',
    copies: [['bus', 88, '27 Jan 2022'], ['tide', 12, '2 Apr 2023', { album: 'Corner Light (Deluxe)' }]] },
  { title: 'Hollow Moon', artist: 'Kite Season', album: 'Tall Grass', ms: 198000, match: 'alike', why: 'Same title and artist, 1 second apart, different recording codes: listen before you decide',
    copies: [['bus', 305, '19 Nov 2022'], ['tide', 77, '6 Oct 2024', { album: 'Quiet Hours, Vol. 3', ms: 199000 }]] },
  { title: 'Kinder Machines', artist: 'DJ Verbena', album: 'Warehouse Notes', ms: 367000, match: 'track', why: 'The Spotify ID is identical', copies: [['peak', 3, '12 Mar 2021'], ['warm', 41, '8 Jun 2022'], ['disco', 160, '30 Aug 2023']],
    others: 'Kinder Machines - Radio Edit, in Peak hour' },
  { title: 'Red Thread', artist: 'Paloma Reyes', album: 'Second Shift', ms: 243000, match: 'track', why: 'The Spotify ID is identical', copies: [['bus', 22, '12 Mar 2021'], ['bus', 419, '23 May 2025']] },
  { title: 'Sundial', artist: 'Tomas Wren', album: 'Postcards EP', ms: 187000, match: 'recording', why: 'The recording code (ISRC) and the length match: one is the single, one the album', copies: [['bus', 51, '4 Sep 2021', { album: 'Sundial (single)' }], ['bus', 333, '6 Oct 2024']],
    others: 'Sundial - Remastered 2024, in this playlist' },
  { title: 'Fold the Map', artist: 'Halfway House Band', album: 'Tall Grass', ms: 291000, match: 'alike', why: 'Same recording code (ISRC), but one is 14 seconds longer: listen before you decide',
    copies: [['bus', 130, '8 Jun 2022'], ['bus', 131, '8 Jun 2022', { album: 'Tall Grass (Expanded)', ms: 305000 }]] },
]

const fill = (n, playlists, extra) => { for (let i = 0; i < n; i++) {
  const recording = i % 4 === 2
  const album = pick(ALBUMS)
  const copies = playlists.map((p, k) => [p, pos(p), pick(DATES), recording && k ? { album: `${album} (Deluxe)` } : undefined])
  if (extra && i % 3 === 0) copies.push([extra, pos(extra), pick(DATES)])
  RECORDINGS.push({ title: TITLES.shift(), artist: pick(ARTISTS), album, ms: 170000 + (seed % 150) * 1000, copies, match: recording ? 'recording' : 'track',
    why: recording ? 'The recording code (ISRC) and the length match, the release differs' : 'The Spotify ID is identical',
    gone: i === 1 && new Set(playlists).size === 2 }) // someone removes the kept copy on Spotify while you review: the run must skip it
} }
fill(12, ['bus', 'tide'], 'liked')
fill(9, ['peak', 'warm'], 'friday')
fill(5, ['peak', 'warm', 'disco'])
fill(6, ['tide', 'drive'], 'summer')
fill(4, ['bus', 'drive'])
fill(3, ['disco', 'liked'])
fill(3, ['peak', 'peak'])
fill(2, ['tide', 'tide'])
fill(1, ['disco', 'disco'])
RECORDINGS.forEach((r, i) => { r.id = i; r.copies = r.copies.map(([p, at, added, v], k) => ({ id: `${i}.${k}`, p, at, added, album: v?.album || r.album, ms: v?.ms || r.ms, version: v ? 1 : 0 })) })
