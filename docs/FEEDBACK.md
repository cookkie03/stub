# Feedback on tracks (#17, D052)

Feedback is what the user says about music. It is stored apart from what models estimate (`track_tags`, `track_audio_features`)
and from Deck decisions, which are about one proposal.

## What can be said

| Kind | About | Values | Used in the ranking |
|---|---|---|---|
| `liking` | the track | like, neutral, dislike | No. Returned as `preference` |
| `familiarity` | the track | known, new | No |
| `tag` | one tag of the track | right, wrong | Yes: a wrong tag is ignored, a right one counts in full |
| `quality` | one tag of the track | like, dislike | No. Collected |
| `fit` | the track in one Target | yes, unsure, no | Yes |
| `reason` | the track in one Target | for, against, on: sound, energy, mood, genre, tempo, era, voice, what the Target is for, variety | No. Collected |
| `note` | the track, or the track in one Target | free text | No, and never interpreted |

"Stop proposing this track" is not here: it is an action of the Deck. Tags come from the taxonomy (D050), so new ones, aliases
and merges need no change here.

## Cases

| Case | How it is told apart |
|---|---|
| Not rated, neutral, dislike | No current event; `neutral`; `dislike` |
| Does not know it | `familiarity: new`, with no `liking` |
| Likes it, but not in this Target | `liking: like` and `fit: no` |
| Fits, though not a favourite | `fit: yes`, whatever `liking` says |
| Right genre, wrong energy | `fit: no`, `reason: genre for`, `reason: energy against` |
| Likes one quality, not the rest | `quality: like` on that tag and `liking: dislike` |
| Not sure | `fit: unsure`: one logit less for this pair, and the Target learns nothing from it |
| Changed mind | A new event. The last one holds, the earlier ones stay in the history |
| Took it back | An event with no value: not rated again |
| Several Targets | One `fit` for each |
| Same recording under another id | Shared, by ISRC. A remix, live or edit has its own ISRC and starts unrated |
| Tag judged, then analyzed again | The answer holds; `analysis_changed` marks it as worth a look |
| Target changed since | The event stores how many tracks the Target had |
| Rejected in the Deck and `fit: yes` | The rejection wins for that proposal |
| Said not to fit a Target it is already in | The next review asks about it, if another Target is likely enough |
| Fit answered for a track already in the Target | "No" stops it from teaching the profile. Spotify is not touched |

## From feedback to ranking

Deterministic: same data, same weights and same rules (`feedback.VERSION`) give the same result.

1. Tag verdicts correct the track's tags.
2. Each Target's profile is built from its members, plus tracks said to fit, minus tracks said not to.
3. Every pair is scored as in D051.
4. A `yes` on the pair goes first with confidence 100, a `no` goes last with 0. The other Targets keep the score they had.

One noisy answer therefore weighs as one track of the Target. Contradictions do not add up, because only the last one holds.

## API

| Endpoint | Use |
|---|---|
| `GET`, `POST /api/tracks/{id}/feedback` | Current state and history; say, change or withdraw (`value: null`) |
| `GET /api/tracks/{id}/matches` | The scoring contract, below |
| `POST /api/tracks/{id}/matches/what-if` | The same answer as if some `fit` or `tag` statements were made. Saves nothing |
| `GET /api/feedback`, `/api/feedback/export` | Summary by Target and recent events; every event |
| `PUT /api/feedback/use` | Rank with or without feedback |

`/matches` keeps the dimensions apart so that each feature can choose:

| Output | Question | Scale |
|---|---|---|
| `preference` | Does the user like the song? | What they said, or null. Never guessed |
| `affinity` | Which Target first? | Logits, only for ordering |
| `confidence` | How often is a pair like this right? | 0–100, calibrated (D051) |
| `probability` | Is it worth proposing? | 0–1, calibrated |
| `variety` | How far out would it sit in the Target? | 0 = closer than every member, 1 = farther than all |
| `evidence`, `missing` | What does the judgement rest on? | Audio or metadata; the signals without data |
| `contributions`, `reasons`, `before` | Why, and what did feedback change? | Logits per signal; place and confidence without feedback |

Sorting uses the fit alone. A playlist generator (#15) can combine `preference` and `variety`.

## Where it is given

- **Library detail**: liking and familiarity in one tap; tags, Targets, reasons and a note one step further. A second tap takes
  an answer back.
- **Settings > Deck**: the switch, totals by Target and the history.
- **Deck**: "Why?" on the slip shown after a rejection: the reasons (`reason: against`), "I don't like it" (`liking: dislike`) and "Not sure it
  doesn't fit" (`fit: unsure`). Nothing is recorded unless it is tapped, and the Deck works the same without it. Undoing the
  rejection keeps what was said.

## What happens next

1. **Discovery session** with the user: about 60 tracks from the Inbox, spread over high, middle and low confidence, answering `fit` for the
   first three Targets with a reason when the answer is "no".
2. Run `python -m backend.scripts.eval_feedback --db copy.db --real`: how often a "yes" scored above a "no".
3. With at least 200 answers over 10 Targets, refit the weights with `fit_matching.py` on membership plus answers, splitting by time and
   by recording. A new version replaces the old one only if macro MRR on later answers improves and no Target with 20 answers or more loses
   more than 0.05. Weights are a versioned file, so going back is a revert.
4. The same threshold applies before reasons or qualities get a weight, and before a taste score is estimated for unrated tracks.
