# What describes a track: outputs, gaps and coverage

Measured on a private copy of the library (18,584 tracks, 18,019 analyzed). Decision: D050.

## What the pipeline produces

| Output | Kind | Source | Before D050 |
|---|---|---|---|
| BPM, key, loudness, loudness range | measured | Essentia | columns, and BPM also as a tag (`126bpm`, 97 different ones) |
| Danceability, instrumental | estimated, 0–1 | EffNet heads | shown as a percentage |
| Happy, sad, relaxed, aggressive, party | estimated, 0–1 | EffNet heads | stored as JSON, not shown |
| Genre and style, 327 names | score per label | EffNet Discogs | style kept, parent genre dropped |
| Vocabulary tags, 38 names | share of a softmax inside a category | CLAP | raw similarity dropped, share shown like a probability |
| Artists | metadata | Spotify | one string, matched by name |
| Release date | metadata of the *album* | Spotify | stored, precision implicit, not shown |

Energy, valence and acousticness are not produced by any integrated model, so there is no such indicator.

## Why there is no intensity score

A CLAP share depends on the other tags of its category: one always leads, even when none fits. An EffNet score is the certainty of a
classifier. Neither is how strongly a track is, say, melancholic, and there are no human labels to check it against. The mood
report (`matching-and-mood-2026-12-22.md`) has the evidence; `mood_annotation.py` collects the labels.

## Artists

8,649 artist ids for 8,602 names: some names belong to more than one artist. Roles: 18,584 primary, 4,181 featured, 10,669 contributor.
*Contributor* covers duos, remixers and guests the title does not mention, because Spotify sends a flat list.

## Dates

| | Tracks |
|---|---|
| Release date with day / month / year precision | 18,399 / 1 / 172 |
| No date | 12 |
| Has an ISRC | 18,571 |
| ISRC year earlier than the release (used as the recording year) | 2,989 |
| … earlier by two years or more: reissues, remasters, compilations | 936 |

The library is recent: 68% of the recordings are from the 2020s, 26% from the 2010s, 5% older. Versions named in the title: 807
remixes, 376 edits, 62 remasters, 52 extended, 47 live, 40 acoustic, 8 re-recordings.

Limits: an ISRC year is when the code was assigned. Codes given to old recordings when they were digitised are later than the
recording, so the year means "or earlier". Covers cannot be recognised from this metadata. `album_type` fills in at the next
sync. A lookup by ISRC in MusicBrainz could give a first release date; its coverage here was not measured.
