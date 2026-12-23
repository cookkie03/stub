# Reviewing Target memberships: does it ask about the right tracks?

Method for D056. Run it again with `python backend/scripts/eval_reviews.py --write`.

- **Data**: synthetic only. The generator of `eval_matching.py` with 12 Targets of 40 tracks, five seeds (7 to 11). A known
  share of tracks sounds like another Target: 10% drawn in the standard library, 20% in the hard one. No real library was
  used, so these numbers compare rules with each other. They do not predict how a real library behaves.
- **Rule under test**: margin 2.0 on `affinity` (logits) and confidence 30, chosen from this grid after D051 changed the scores.
- **All members / trimmed**: a Target's profile learned from every member, or only from those the first pass did not doubt.
- **Asked**: cards shown, as a share of all memberships. **Right Target**: moves that point to where the track really
  belongs. **Misplaced found**: misplaced tracks sent to the right Target. **Well placed, move proposed**: false moves.

**Result.** At the chosen rule a well placed track is asked to move in 0.1% of cases (0.7% in the hard library), and 97% of the
moves point to the right Target (88% hard). It finds 70% of the misplaced tracks (30% hard). The rule used before D051, on the old
scores, was less careful and found more: 0.4% and 1.7% false moves, 94% and 83% right, 79% and 50% found. A margin of 1.0 finds more, but misses
the goals below. Trimming the profiles is still not used.

**Why 2.0 and not 1.5**, which also meets the goals: on a copy of the real library, 1.5 raised 1,331 questions for about 14,700
memberships (9%), against 949 (6%) with the old rule. In a sample of 1,500 tracks, 2.0 proposed to move 6% of memberships. Whether those
moves are right is not known there: nobody has judged them.

**Goals to hold in later changes**: false moves under 1% (standard) and 2.5% (hard), right Target at least 90% and 80%.

## Standard library

| Margin | Confidence | Profile | Asked | Moves | Right Target | Misplaced found | Well placed, move proposed |
|---|---|---|---|---|---|---|---|
| 0.0 | 0 | all members | 10.4% | 249 | 74% | 81% | 2.3% |
| 0.0 | 0 | trimmed | 11.4% | 273 | 67% | 80% | 3.3% |
| 0.0 | 30 | all members | 10.4% | 234 | 74% | 76% | 2.3% |
| 0.0 | 30 | trimmed | 11.4% | 258 | 68% | 76% | 3.2% |
| 0.0 | 50 | all members | 10.4% | 201 | 74% | 65% | 2.3% |
| 0.0 | 50 | trimmed | 11.4% | 224 | 67% | 65% | 3.2% |
| 0.5 | 0 | all members | 9.0% | 216 | 85% | 80% | 1.0% |
| 0.5 | 0 | trimmed | 9.6% | 231 | 79% | 80% | 1.6% |
| 0.5 | 30 | all members | 9.0% | 202 | 86% | 76% | 1.0% |
| 0.5 | 30 | trimmed | 9.6% | 216 | 81% | 76% | 1.6% |
| 0.5 | 50 | all members | 9.0% | 173 | 86% | 65% | 1.0% |
| 0.5 | 50 | trimmed | 9.6% | 187 | 80% | 65% | 1.6% |
| 1.0 | 0 | all members | 8.0% | 193 | 92% | 78% | 0.4% |
| 1.0 | 0 | trimmed | 8.3% | 200 | 88% | 77% | 0.6% |
| 1.0 | 30 | all members | 8.0% | 180 | 94% | 74% | 0.4% |
| 1.0 | 30 | trimmed | 8.3% | 189 | 90% | 75% | 0.6% |
| 1.0 | 50 | all members | 8.0% | 154 | 95% | 64% | 0.4% |
| 1.0 | 50 | trimmed | 8.3% | 161 | 91% | 64% | 0.6% |
| 1.5 | 0 | all members | 7.6% | 183 | 95% | 76% | 0.1% |
| 1.5 | 0 | trimmed | 7.9% | 189 | 92% | 76% | 0.3% |
| 1.5 | 30 | all members | 7.6% | 172 | 97% | 73% | 0.1% |
| 1.5 | 30 | trimmed | 7.9% | 178 | 94% | 73% | 0.3% |
| 1.5 | 50 | all members | 7.6% | 148 | 98% | 63% | 0.1% |
| 1.5 | 50 | trimmed | 7.9% | 153 | 95% | 64% | 0.3% |
| 2.0 | 0 | all members | 7.2% | 174 | 96% | 73% | 0.1% |
| 2.0 | 0 | trimmed | 7.4% | 177 | 95% | 73% | 0.2% |
| 2.0 | 30 | all members | 7.2% | 166 | 97% | 70% | 0.1% |
| 2.0 | 30 | trimmed | 7.4% | 170 | 96% | 72% | 0.2% |
| 2.0 | 50 | all members | 7.2% | 146 | 98% | 62% | 0.1% |
| 2.0 | 50 | trimmed | 7.4% | 149 | 97% | 63% | 0.2% |

## Hard library

| Margin | Confidence | Profile | Asked | Moves | Right Target | Misplaced found | Well placed, move proposed |
|---|---|---|---|---|---|---|---|
| 0.0 | 0 | all members | 25.2% | 606 | 44% | 62% | 12.7% |
| 0.0 | 0 | trimmed | 28.0% | 671 | 41% | 64% | 16.0% |
| 0.0 | 30 | all members | 25.2% | 492 | 42% | 48% | 12.7% |
| 0.0 | 30 | trimmed | 28.0% | 587 | 39% | 54% | 16.0% |
| 0.0 | 50 | all members | 25.2% | 360 | 29% | 24% | 12.4% |
| 0.0 | 50 | trimmed | 28.0% | 440 | 29% | 29% | 15.4% |
| 0.5 | 0 | all members | 18.5% | 443 | 54% | 56% | 7.0% |
| 0.5 | 0 | trimmed | 21.2% | 508 | 50% | 59% | 9.6% |
| 0.5 | 30 | all members | 18.5% | 362 | 56% | 47% | 7.0% |
| 0.5 | 30 | trimmed | 21.2% | 435 | 50% | 50% | 9.6% |
| 0.5 | 50 | all members | 18.5% | 246 | 41% | 23% | 7.0% |
| 0.5 | 50 | trimmed | 21.2% | 317 | 38% | 28% | 9.5% |
| 1.0 | 0 | all members | 13.3% | 320 | 67% | 50% | 3.3% |
| 1.0 | 0 | trimmed | 15.5% | 373 | 62% | 54% | 5.1% |
| 1.0 | 30 | all members | 13.3% | 277 | 70% | 45% | 3.3% |
| 1.0 | 30 | trimmed | 15.5% | 330 | 63% | 48% | 5.1% |
| 1.0 | 50 | all members | 13.3% | 171 | 57% | 23% | 3.3% |
| 1.0 | 50 | trimmed | 15.5% | 218 | 50% | 25% | 5.1% |
| 1.5 | 0 | all members | 9.3% | 223 | 78% | 40% | 1.7% |
| 1.5 | 0 | trimmed | 11.1% | 267 | 70% | 43% | 2.8% |
| 1.5 | 30 | all members | 9.3% | 207 | 80% | 38% | 1.7% |
| 1.5 | 30 | trimmed | 11.1% | 241 | 73% | 41% | 2.8% |
| 1.5 | 50 | all members | 9.3% | 128 | 72% | 21% | 1.7% |
| 1.5 | 50 | trimmed | 11.1% | 164 | 64% | 24% | 2.8% |
| 2.0 | 0 | all members | 6.4% | 154 | 85% | 31% | 0.7% |
| 2.0 | 0 | trimmed | 7.7% | 184 | 78% | 33% | 1.4% |
| 2.0 | 30 | all members | 6.4% | 145 | 88% | 30% | 0.7% |
| 2.0 | 30 | trimmed | 7.7% | 170 | 81% | 32% | 1.4% |
| 2.0 | 50 | all members | 6.4% | 100 | 86% | 20% | 0.7% |
| 2.0 | 50 | trimmed | 7.7% | 120 | 76% | 21% | 1.4% |
