# Reviewing Target memberships: does it ask about the right tracks?

Method for D056. Run it again with `python backend/scripts/eval_reviews.py --write`.

- **Data**: synthetic only. The generator of `eval_matching.py` with 12 Targets of 40 tracks, five seeds (7 to 11). A known
  share of tracks sounds like another Target: 10% drawn in the standard library, 20% in the hard one. No real library was
  used, so these numbers compare rules with each other. They do not predict how a real library behaves.
- **Rule under test**: margin 0.10 and confidence 60, fixed before the run. The other rows show how much depends on it.
- **All members / trimmed**: a Target's profile learned from every member, or only from those the first pass did not doubt.
- **Asked**: cards shown, as a share of all memberships. **Right Target**: moves that point to where the track really
  belongs. **Misplaced found**: misplaced tracks sent to the right Target. **Well placed, move proposed**: false moves.

**Result.** At the chosen rule a well placed track is asked to move in 0.4% of cases (1.7% in the hard library), and 94% of
the moves point to the right Target (83% hard). Without a margin, false moves are 6.9% and 21.5%. Trimming the profiles
finds slightly more, but at the same margin false moves rise to 0.7% and 3.6%, so it is not used.

**Goals to hold in later changes**: false moves under 1% (standard) and 2.5% (hard), right Target at least 90% and 80%.

## Standard library

| Margin | Confidence | Profile | Asked | Moves | Right Target | Misplaced found | Well placed, move proposed |
|---|---|---|---|---|---|---|---|
| 0.00 | 0 | all members | 14.7% | 352 | 55% | 84% | 6.9% |
| 0.00 | 0 | trimmed | 18.2% | 436 | 44% | 84% | 10.6% |
| 0.00 | 60 | all members | 14.7% | 346 | 54% | 82% | 6.9% |
| 0.00 | 60 | trimmed | 18.2% | 431 | 44% | 83% | 10.6% |
| 0.00 | 75 | all members | 14.7% | 207 | 64% | 58% | 3.4% |
| 0.00 | 75 | trimmed | 18.2% | 321 | 44% | 62% | 8.0% |
| 0.05 | 0 | all members | 9.9% | 237 | 80% | 83% | 2.0% |
| 0.05 | 0 | trimmed | 11.2% | 270 | 70% | 83% | 3.5% |
| 0.05 | 60 | all members | 9.9% | 231 | 80% | 81% | 2.0% |
| 0.05 | 60 | trimmed | 11.2% | 264 | 70% | 81% | 3.5% |
| 0.05 | 75 | all members | 9.9% | 177 | 75% | 58% | 2.0% |
| 0.05 | 75 | trimmed | 11.2% | 218 | 65% | 62% | 3.5% |
| 0.10 | 0 | all members | 8.3% | 199 | 94% | 82% | 0.4% |
| 0.10 | 0 | trimmed | 8.6% | 207 | 91% | 82% | 0.7% |
| 0.10 | 60 | all members | 8.3% | 193 | 94% | 79% | 0.4% |
| 0.10 | 60 | trimmed | 8.6% | 201 | 92% | 80% | 0.7% |
| 0.10 | 75 | all members | 8.3% | 141 | 93% | 57% | 0.4% |
| 0.10 | 75 | trimmed | 8.6% | 156 | 89% | 61% | 0.7% |
| 0.15 | 0 | all members | 7.5% | 179 | 98% | 76% | 0.1% |
| 0.15 | 0 | trimmed | 7.9% | 190 | 98% | 81% | 0.1% |
| 0.15 | 60 | all members | 7.5% | 173 | 98% | 74% | 0.1% |
| 0.15 | 60 | trimmed | 7.9% | 184 | 99% | 79% | 0.1% |
| 0.15 | 75 | all members | 7.5% | 127 | 98% | 55% | 0.1% |
| 0.15 | 75 | trimmed | 7.9% | 139 | 99% | 60% | 0.1% |

## Hard library

| Margin | Confidence | Profile | Asked | Moves | Right Target | Misplaced found | Well placed, move proposed |
|---|---|---|---|---|---|---|---|
| 0.00 | 0 | all members | 33.6% | 806 | 41% | 77% | 21.5% |
| 0.00 | 0 | trimmed | 40.5% | 971 | 35% | 80% | 29.4% |
| 0.00 | 60 | all members | 33.6% | 736 | 39% | 67% | 21.5% |
| 0.00 | 60 | trimmed | 40.5% | 934 | 35% | 76% | 29.4% |
| 0.00 | 75 | all members | 33.6% | 328 | 37% | 28% | 9.9% |
| 0.00 | 75 | trimmed | 40.5% | 655 | 29% | 44% | 23.0% |
| 0.05 | 0 | all members | 20.2% | 484 | 60% | 68% | 7.9% |
| 0.05 | 0 | trimmed | 26.8% | 643 | 50% | 75% | 14.2% |
| 0.05 | 60 | all members | 20.2% | 434 | 60% | 61% | 7.9% |
| 0.05 | 60 | trimmed | 26.8% | 610 | 50% | 72% | 14.2% |
| 0.05 | 75 | all members | 20.2% | 286 | 42% | 28% | 7.9% |
| 0.05 | 75 | trimmed | 26.8% | 458 | 37% | 40% | 14.1% |
| 0.10 | 0 | all members | 12.0% | 288 | 80% | 54% | 1.7% |
| 0.10 | 0 | trimmed | 16.0% | 385 | 74% | 66% | 3.6% |
| 0.10 | 60 | all members | 12.0% | 257 | 83% | 50% | 1.7% |
| 0.10 | 60 | trimmed | 16.0% | 351 | 76% | 62% | 3.6% |
| 0.10 | 75 | all members | 12.0% | 137 | 72% | 23% | 1.7% |
| 0.10 | 75 | trimmed | 16.0% | 219 | 64% | 33% | 3.6% |
| 0.15 | 0 | all members | 7.0% | 167 | 87% | 34% | 0.3% |
| 0.15 | 0 | trimmed | 9.4% | 226 | 86% | 45% | 0.6% |
| 0.15 | 60 | all members | 7.0% | 148 | 93% | 32% | 0.3% |
| 0.15 | 60 | trimmed | 9.4% | 202 | 92% | 43% | 0.6% |
| 0.15 | 75 | all members | 7.0% | 71 | 89% | 15% | 0.3% |
| 0.15 | 75 | trimmed | 9.4% | 110 | 88% | 23% | 0.6% |
