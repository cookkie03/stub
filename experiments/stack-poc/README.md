# Stack proof of concept (#23)

Throwaway code behind [`docs/STACK_STUDY.md`](../../docs/STACK_STUDY.md). The app does not import it, the image does not
contain it and CI does not run it. Delete the folder once D059 is decided.

One slice of the Library, `GET /api/tracks` with every filter and order plus "similar tracks", in three versions:

| Version | Files |
|---|---|
| The app as it is | `backend/app/api/library.py`, untouched |
| Python with declared answers, types generated for the frontend | `contract.py`, `server_py.py`, `consumer-hybrid.js` |
| TypeScript end to end (Node, Hono, zod, `node:sqlite`) | `server.ts`, `client.ts`, `consumer-ts.js` |

The database is synthetic: 10,000 tracks written through Stub's own migrations by `seed.py`.

```bash
npm ci
python server_py.py --openapi openapi.json && npm run types && npm run check
python -m pytest test_poc.py -p no:cacheprovider   # parity and drift
python bench.py                                    # latency, memory, start-up
python sql_only.py                                 # the same queries with no web server
```

Python needs `backend/requirements-dev.txt`, Node 24 or later. The servers run one at a time on port 8787.
