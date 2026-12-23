# Stub for agents: the MCP server

Stub answers [MCP](https://modelcontextprotocol.io) at `/mcp`, in the same app and container as the UI. An agent can search
the library, read and decide proposals, change roles and settings, and apply to Spotify in two steps. Reasons: D060 in
`docs/DECISIONS.md`.

- **Transport**: Streamable HTTP, without sessions. Clients of revision 2026-07-28 and older handshake clients both work.
- **Address**: `http://127.0.0.1:8090/mcp` on the host, `https://stub.your-tailnet.ts.net/mcp` from the tailnet.
- **Access**: a bearer token. There is none at first, so nobody gets in until you create one.
- **Account**: agents need exactly one Spotify account connected in Stub.

## 1. Create a token

On the host that runs the container. `full` gives every tool, `read` only those that change nothing.

```bash
docker exec stub python -m backend.app.mcp_server create full
```

It says where the token is, not what it is: a `0600` file in the data volume. Running it again replaces the token, and
`revoke full` removes it. Both count at once, without a restart. Treat a `full` token like the open app.

## 2. Connect Claude Code

**On the host itself**, let Claude Code ask for the token at each connection. No copy of it ends up in a configuration file:

```bash
claude mcp add-json --scope user stub '{"type":"http","url":"http://127.0.0.1:8090/mcp","headersHelper":"docker exec stub python -m backend.app.mcp_server headers full"}'
```

**From another machine of the tailnet**, use the same command over SSH as the helper (it must answer within 10 seconds
and without asking for a password):

```bash
claude mcp add-json --scope user stub '{"type":"http","url":"https://stub.your-tailnet.ts.net/mcp","headersHelper":"ssh your-host docker exec stub python -m backend.app.mcp_server headers full"}'
```

Or keep the token in an environment variable. The single quotes matter: the file then holds the name, not the value.

```bash
claude mcp add --scope user --transport http stub https://stub.your-tailnet.ts.net/mcp --header 'Authorization: Bearer ${STUB_MCP_TOKEN}'
```

`claude mcp list` should say `stub … ✔ Connected`. Then ask, for example: *"Show me the ten most confident proposals in Stub"*
or *"Approve the ones for this Target above 90, then show me what an apply would do"*.

## 3. Connect any other client

Most clients take this JSON, some with `"type": "streamable-http"`. Put the token in with whatever the client offers for
secrets:

```json
{
  "mcpServers": {
    "stub": {
      "type": "http",
      "url": "https://stub.your-tailnet.ts.net/mcp",
      "headers": { "Authorization": "Bearer ${STUB_MCP_TOKEN}" }
    }
  }
}
```

From Python, with the official SDK (`pip install mcp`):

```python
import asyncio, os
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

async def main():
    headers = {"Authorization": f"Bearer {os.environ['STUB_MCP_TOKEN']}"}
    async with (httpx2.AsyncClient(headers=headers, timeout=60) as http,
                Client(streamable_http_client("http://127.0.0.1:8090/mcp", http_client=http)) as stub):
        print([tool.name for tool in (await stub.list_tools()).tools])
        print((await stub.call_tool("search_tracks", {"query": "night", "bpm_min": 120})).structured_content)

asyncio.run(main())
```

## Tools

Each has a typed input and output schema, which the client shows. An unknown or misspelt argument is refused, not ignored.

| Tool | What it does | Changes |
|---|---|---|
| `get_status` | Library size, proposals by state, analysis queue, last sync, outcome of the last sync or apply an agent started | nothing |
| `search_tracks` | Search with the Library's filters, sorted, in pages | nothing |
| `list_filter_values` | The values a filter can take, with counts | nothing |
| `get_track` | Features, tags, playlists and similar tracks | nothing |
| `list_playlists` | Playlists with id, role and waiting proposals | nothing |
| `list_proposals` | Proposals (Inbox or review) with confidence, reasons and `revision` | nothing |
| `list_decisions` | Decision history with every change and who made it | nothing |
| `get_settings` | Defaults for moves, choices, rejections and reviews | nothing |
| `preview_apply` | What an apply would add and remove now, and its `plan_token` | nothing |
| `decide_proposal` | Approve (also into another Target), reject, keep, reopen | Stub |
| `update_playlist` | Role, and whether an apply takes tracks out of that Inbox | Stub |
| `update_settings` | The same defaults as Settings > Deck | Stub |
| `sync_from_spotify` | Read the playlists again | Stub |
| `apply_to_spotify` | Write the previewed plan | **Spotify** |

**Writing to Spotify** takes `preview_apply`, then `apply_to_spotify` with the `plan_token` it returned. The token names
exactly that set of additions and removals. If anything in it changed since, in the UI too, the call is refused and nothing
is written. Claude Code asks you to confirm every `apply_to_spotify`, whatever its permission mode; in `claude -p` it is
denied. Other clients may not ask, so give them a `read` token if that worries you.

**Long calls**: a sync or an apply that takes over 45 seconds answers `running` and goes on. `get_status` has its outcome.

**Not available to agents**: accounts and the Spotify app, the tag vocabulary, YouTube recordings, snippets.

## When it does not work

| What you see | Why |
|---|---|
| `401 Missing or wrong token` | No token yet, or it was replaced or revoked |
| `400 Invalid host header` | The address is not in `CURATOR_ALLOWED_HOSTS` |
| `403` | The request came from a web page (it has an `Origin`) |
| "Log in with Spotify" | No Spotify account connected in Stub, or more than one |

Calls are logged with tool name, outcome and duration, never with arguments: `docker compose logs curator | grep curator.mcp`.
