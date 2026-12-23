# One stack or two? A study for issue #23

Written on 2026-12-23 against `main` at `29d7441`. The decision it proposes, D059 in
[`DECISIONS.md`](DECISIONS.md), was accepted on 2026-12-23.

**Recommendation: keep Python and React, and make the contract between them typed.** Do not migrate the backend.

- The gap is real: none of the 41 HTTP operations declares what it returns, so nothing checks what the frontend reads.
- Closing it in Python took 45 lines for the slice tried here. It caught the same broken field and the same removed state
  as a TypeScript backend did.
- A TypeScript backend would still need Python for the audio models, so it would move the language boundary, not remove it.

Each figure below is marked **measured** (on this repository, reproducible), **documented** (official source, linked) or
**estimated** (reasoning, not evidence).

## 1. What there is today

The issue describes the frontend as TypeScript. It is plain JavaScript (`.jsx`) with no type checking, which matters here:
moving to TypeScript would touch both sides.

### Size (measured)

| Part | Lines | Tied to Python? |
|---|---|---|
| Audio worker and snippets (`backend/app/audio`) | 909 | Essentia, CLAP and `yt-dlp`: yes. The `ffmpeg` calls: no |
| Matching and reviews | 569 | numpy, replaceable with effort |
| API routes | 1,064 | No, apart from numpy in "similar tracks" |
| Everything else in `backend/app`: sync, auth, apply, decisions, database, jobs | 2,103 | No |
| SQL migrations | 435 | No |
| Frontend (`src`), CSS included | 3,917 | No |
| Python tests | 3,173 (205 test functions) | Yes |
| Browser tests (`e2e`) | 1,512 (45 tests) | Their server and fake Spotify are Python |

### Where the two sides meet

| Coupling | Today | Checked by |
|---|---|---|
| Requests | 13 Pydantic models, plus typed query parameters | FastAPI, at run time |
| Answers | Plain `dict`; OpenAPI describes 0 of 41 operations, a few of which are redirects or streams (measured) | Browser tests only |
| Calls | 45 `api(...)` call sites in `src`, one wrapper in `src/api.js` | Browser tests only |
| Analysis and curation states | In `track_query.py`, again in `libraryQuery.js` | Nothing |
| Library orders and their default direction | In `track_query.py`, again in `libraryQuery.js` | Nothing |
| Audio snippet | A streamed MP3 response | Tests on each side |

### Asynchronous work

- **Jobs**: threads in the web process run the sync (every 30 minutes), the daily backup and the audio queue.
- **Audio models**: a spawned child process, reached through a pipe. A second short-lived child computes the CLAP text side.
- **After a response**: re-ranking runs in the background. D053 measured 15 to 17 s of it on 32,100 cards.
- **There is no internal HTTP to remove.** The backend is one process plus its audio child. The only HTTP between Stub's own
  parts is browser to server, which a phone on the tailnet needs in any language.

### Does the split cost anything today? (measured on the git history)

- Of 75 commits since 2026-12-01 that touch the app, 17 (23%) change both backend and frontend. That is ordinary feature
  work, and a single language would not reduce it.
- Of the 20 commits whose subject starts with "fix", one touches both sides, and its description is about layout and wording,
  not a mismatched contract.

So the missing contract is a risk that has not yet produced a recorded bug. That argues for a cheap remedy.

## 2. The alternatives

| | A. TypeScript end to end | B. Python end to end | C. Python with a typed contract | D. Other runtimes |
|---|---|---|---|---|
| Shared types | Inferred, no generation step | One language | Generated from FastAPI | Depends |
| React PWA, gestures, offline shell | Kept | Rewritten | Kept | Kept |
| Essentia and CLAP | Python stays as a service | Kept | Kept | Python stays |
| Runtimes in the image | Python and Node | Python | Python | Python and one more |
| Code to rewrite | About 3,170 lines of backend, or 3,740 with matching, plus most Python tests | About 3,900 lines of frontend | None; annotations per route | As A |
| SQLite file and migrations | Kept; the runner is ported | Kept | Untouched | As A |
| Security surface | Login, CSRF, sessions and tokens rewritten | A new UI runtime | Unchanged | As A |
| Debugging | Node, plus Python for audio | One language, through a UI framework | As today | Three languages |
| Skills needed | TypeScript, plus Python for audio | Python, plus the chosen framework | As today, plus JSDoc types | One more language |
| Rollback | Two backends until parity | Two frontends until parity | Remove annotations or a CI step | As A |

### A. TypeScript end to end

- **The ecosystem is ready for the web part.** `node:sqlite` is marked stable in the current
  [Node documentation](https://github.com/nodejs/node/blob/main/doc/api/sqlite.md), after being a release candidate in 24.15.
  Node runs `.ts` files directly, [type stripping being stable](https://github.com/nodejs/node/blob/main/doc/api/typescript.md),
  but not `.tsx`. Hono [infers client types from the server's routes](https://hono.dev/docs/guides/rpc) (documented).
- **The audio part is not.** The npm package [essentia.js](https://www.npmjs.com/package/essentia.js) last released 0.1.3 in
  June 2021, while `essentia-tensorflow` released in May 2026. [Transformers.js](https://huggingface.co/docs/transformers.js)
  supports CLAP, but Stub loads its own slimmed music checkpoint: matching its output would need a new accuracy study (documented; the last point is estimated).
- **So the image keeps Python.** Of its layers, 2.58 GB are Python packages, 825 MB models and 461 MB system packages with
  `ffmpeg` (measured). The app's own backend is 393 kB. Node would be added on top.
- **CPU-heavy work needs care.** JavaScript runs on one thread, so a re-rank of 15 s would hold every request unless it moves
  to a worker thread or stays in Python (estimated from D053).

### B. Python end to end

- **Python in the browser**: the core files of [Pyodide](https://pyodide.org) 314.0.8 are 6.3 MB gzipped, before any
  package or app code. Stub's whole JavaScript is 167 kB gzipped (both measured). Pyodide also has no threads or
  multiprocessing ([documented](https://pyodide.org/en/stable/usage/wasm-constraints.html)).
- **Python-driven UI** (NiceGUI, Reflex, Flet): all three are actively released. None was tried here. The Deck's swipe
  physics, the service worker and the Cloakroom design would have to be rebuilt on someone else's components (estimated).
- It would discard the part of Stub the project cares most about, to unify the part that causes no recorded bugs.

### C. Python with a typed contract

- FastAPI [validates, documents and filters answers](https://fastapi.tiangolo.com/tutorial/response-model/) once a response
  model is declared, and [recommends generating TypeScript clients](https://fastapi.tiangolo.com/advanced/generate-clients/)
  from the resulting OpenAPI (documented).
- The frontend can stay in JavaScript: TypeScript checks `.jsx` files through JSDoc comments. Run on `src` as it is, the
  non-strict check reports 58 errors (measured). At least 21 of them come from one missing annotation, on `api()` in `src/api.js`.
- RPC frameworks or gRPC would add a protocol to solve the same problem. Not pursued.

### D. Other runtimes

Go or Rust would add a third language and keep Python for audio. Bun and Deno change the runtime of option A, not its
balance. Embedding Python in Node, or the reverse, joins two dependency trees in one process. None has a benefit that
answers a problem found in section 1, so none was tried.

## 3. Proof of concept

The slice is the Library list, the most parameterised read in the app: 15 filters, 13 orders, a secondary order and paging,
plus "similar tracks", which compares embeddings. Code and instructions: [`experiments/stack-poc`](../experiments/stack-poc).

### Parity and contract (measured, 36 tests pass)

| Check | Python, declared answers | TypeScript |
|---|---|---|
| 30 list queries, 7 of them invalid, against today's app | Identical | Identical |
| Similar tracks for 21 ids | Reference | Identical |
| A field renamed on the server | Frontend check fails | Frontend check fails |
| A state removed on the server | Frontend check fails | Frontend check fails |
| A column missing from the SQL | Refused when the answer is built | **Not noticed**: the field is silently absent |
| Lines for the slice | 45 added | 146, replacing about 175 of Python |

The missing column shows a limit of sharing types: rows from SQLite are untyped in TypeScript too, so the shape is asserted by
hand. Parsing every answer with zod would catch it, at a cost not measured here.

Frictions met: `openapi-typescript` 7.13 fails with TypeScript 7 and declares support for 5.x only; Hono's typed client
could not be expressed in JSDoc and needed one `.ts` module.

### Speed and footprint (measured)

Median latency in ms, lowest and highest of three runs of 60 requests (30 for "Similar"). Ryzen 5 PRO 4650G, load average 6 to 18 because
other work was running, so read differences under about 20% as noise.

| Request | Today | Python, declared | TypeScript |
|---|---|---|---|
| List, default order | 62–66 | 58–68 | 35–41 |
| List, filtered and sorted | 32–34 | 25–35 | 19–23 |
| List, last page | 93–200 | 75–98 | 45–59 |
| List, 500 rows | 94–106 | 94–120 | 48–63 |
| Similar tracks, 5,000 embeddings | 46–57 | 46–52 | 49–64 |
| Default list while another client loops on Similar | 77–94 | 77–93 | 82–110 |

| | Python | TypeScript |
|---|---|---|
| Start to first answer | 0.6–1.2 s, whole app | 0.3–0.4 s, this slice only |
| Memory after the run (PSS) | 84–103 MB, whole app | 159–181 MB, this slice only |

**The faster lists come mostly from SQLite, not from the language.** The same two queries with no web server:

| | SQLite | Median |
|---|---|---|
| Python, standard library | 3.47.1 | 43–54 ms |
| Node 26 | 3.53.4 | 26–40 ms |
| Python, `apsw` package | 3.55.0 | 22–24 ms |

The production image has SQLite 3.46.1. A newer SQLite could give Stub most of this gain without a migration. That was
measured on synthetic data and this one pair of queries, and deserves its own check.

**Deployment** was compared from the layers of the existing image. No PoC image was built.

## 4. Cost, risk and benefit

| | A. TypeScript backend | C. Typed contract |
|---|---|---|
| Benefit | Types without a generation step | The same checks at the boundary, plus validated answers |
| Work | Rewrite about 3,170 lines, port most of 205 tests, keep Python for audio | Response models for the JSON routes, one CI step, 58 type errors |
| Main risk | Regressions in sync, apply and login, which write to Spotify and hold tokens | A wrong model turns a working answer into an error, or drops an undeclared field |
| How it is contained | Both backends on one database until parity | Tests compare answers before and after each route |
| Effect on audio | A new process boundary around it | None |

No durations are given: this repository has no data to base them on.

Work in progress strengthens the case for Python. The MCP server in PR #39 is written in Python inside the app and reuses its
state types, so agents are a second consumer of the same domain code.

## 5. Roadmap

Each phase is its own pull request, changes no behaviour, and can be reverted alone. None touches the database, the audio
worker or the image's runtimes.

| Phase | Work | Done when | Rollback |
|---|---|---|---|
| 1. Check the frontend | JSDoc on `api()`, then the remaining errors; non-strict `tsc` in CI, as a development dependency | 0 errors on `src`, bundle unchanged | Remove the CI step |
| 2. Library contract | Response models for the Library routes, generated types, a CI check that they are current | Same answers as before in tests; a renamed field fails CI | Remove the models |
| 3. Deck contract | Proposals, decisions, reviews and apply | As phase 2 | As phase 2 |
| 4. The rest | Settings, session, jobs, audio sources; states and orders typed from the generated contract | Every JSON route describes its answer | As phase 2 |

- **Order**: 1 before 2, because generated types are useless unchecked. 3 and 4 are independent of each other.
- **Compatibility**: paths, parameters and JSON stay the same, so an installed PWA keeps working across a deploy.
- **Stop after phase 2** if the models cost more upkeep than the errors they catch.

### When to look at this again

Reopen the TypeScript question only if one of these becomes true:

1. The audio models run in JavaScript with the accuracy recorded in `docs/eval`, so Python could really leave the image.
2. The audio worker moves to its own service or machine for other reasons, leaving a backend with no Python dependency.
3. Contract bugs keep reaching `main` after phase 4.

A migration would then go one router at a time behind the same paths, reads before writes, with sync, apply and login last.
Both backends would share the SQLite file, only one of them running migrations and writing, and the Python route would stay
available until its replacement passes the same tests.

## 6. Limits of this study

- One slice, read-only. Writes, sessions, streaming and jobs were not ported.
- Synthetic data, one busy machine, Node 26 on the host. The image builds the frontend with Node 22.
- The TypeScript slice skips sessions and middleware, which favours it slightly.
- Python UI frameworks and CLAP in JavaScript were judged from documentation, not tried.
