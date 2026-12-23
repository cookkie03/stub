"""The MCP server (D060), through the official client and the real endpoint, with the fake Spotify behind it."""
from __future__ import annotations

import json
import logging

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from backend.app import mcp_server
from tests.fakes.spotify import make_track

READS = {"get_status", "search_tracks", "list_filter_values", "get_track", "list_playlists", "list_proposals", "list_decisions",
         "get_settings", "preview_apply"}
WRITES = {"decide_proposal", "update_playlist", "update_settings", "sync_from_spotify", "apply_to_spotify"}


class Agent:
    """An MCP client holding one token. Every call opens its own connection, like a new agent would."""

    def __init__(self, client, token, mode="auto"):
        self.client, self.token, self.mode = client, token, mode

    def use(self, action):
        async def session():
            transport = httpx2.ASGITransport(app=self.client.app)
            async with (httpx2.AsyncClient(transport=transport, headers={"Authorization": f"Bearer {self.token}"}) as http,
                        Client(streamable_http_client("http://testserver/mcp", http_client=http), mode=self.mode) as mcp):
                return await action(mcp)
        return self.client.portal.call(session)

    def tools(self):
        return {t.name: t for t in self.use(lambda mcp: mcp.list_tools()).tools}

    def raw(self, name, **arguments):
        return self.use(lambda mcp: mcp.call_tool(name, arguments))

    def call(self, name, **arguments):
        result = self.raw(name, **arguments)
        assert not result.is_error, result.content[0].text
        return result.structured_content

    def refused(self, name, **arguments):
        result = self.raw(name, **arguments)
        assert result.is_error, result.structured_content
        return result.content[0].text


def token(settings, access="full"):
    return mcp_server.create_token(settings.data_dir, access).read_text()


@pytest.fixture
def agent(client, settings):
    return Agent(client, token(settings))


def pick(agent, track="dup", source="Inbox", target="Alpha", **filters):
    return next(p for p in agent.call("list_proposals", **filters)["proposals"]
                if (p["track_id"], p["source"]["name"], p["target"]) == (track, source, target))


def decide(agent, decision, card=None, **arguments):
    card = card or pick(agent)
    return agent.call("decide_proposal", proposal_id=card["id"], revision=card["revision"], decision=decision, **arguments)


# --- discovery

@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_a_client_of_either_protocol_era_finds_the_tools(client, settings, mode):
    tools = Agent(client, token(settings), mode).tools()
    assert set(tools) == READS | WRITES
    for name, tool in tools.items():
        assert tool.description and tool.title and tool.output_schema, name
        assert tool.input_schema["additionalProperties"] is False, name
        assert tool.annotations.read_only_hint is (name in READS), name
    assert {n for n, t in tools.items() if t.annotations.destructive_hint} == {"apply_to_spotify"}
    assert tools["apply_to_spotify"].meta["anthropic/requiresUserInteraction"] is True


# --- authorization

def rpc(client, authorization=None, **headers):
    if authorization:
        headers["Authorization"] = authorization
    return client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})


def test_nobody_gets_in_until_a_token_exists(client):
    for authorization in (None, "Bearer", "Bearer ", "Bearer x", "Basic x"):
        response = rpc(client, authorization)
        assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


def test_an_empty_token_file_opens_nothing(client, settings):
    mcp_server.create_token(settings.data_dir, "full").write_text("")
    assert rpc(client, "Bearer ").status_code == rpc(client, "Bearer x").status_code == 401


def test_a_replaced_or_revoked_token_stops_working_at_once(client, settings, monkeypatch, capsys):
    monkeypatch.setattr(mcp_server, "load_settings", lambda: settings)
    old = token(settings)
    assert Agent(client, old).tools()
    new = token(settings)
    assert rpc(client, f"Bearer {old}").status_code == 401 and Agent(client, new).tools()
    assert mcp_server.main(["revoke", "full"]) == 0
    assert rpc(client, f"Bearer {new}").status_code == 401
    assert new not in capsys.readouterr().out


def test_the_command_keeps_the_token_private(settings, monkeypatch, capsys):
    monkeypatch.setattr(mcp_server, "load_settings", lambda: settings)
    assert mcp_server.main(["headers", "read"]) == 1 and mcp_server.main(["create", "all"]) == 2
    assert mcp_server.main(["create", "read"]) == 0
    path = mcp_server.token_path(settings.data_dir, "read")
    assert path.stat().st_mode & 0o777 == 0o600
    printed = capsys.readouterr()
    assert path.read_text() not in printed.out + printed.err
    assert mcp_server.main(["headers", "read"]) == 0
    assert json.loads(capsys.readouterr().out) == {"Authorization": f"Bearer {path.read_text()}"}


def test_a_read_token_sees_and_runs_only_the_reading_tools(library, settings):
    reader = Agent(library.client, token(settings, "read"))
    assert set(reader.tools()) == READS
    card = pick(reader)
    for name, arguments in (("decide_proposal", {"proposal_id": card["id"], "revision": card["revision"], "decision": "approve"}),
                            ("apply_to_spotify", {"plan_token": "x"}), ("sync_from_spotify", {})):
        assert "Unknown tool" in reader.refused(name, **arguments)
    assert library.card("dup", "Inbox", "Alpha")["status"] == "pending"


def test_a_web_page_cannot_use_the_endpoint(client, settings):
    assert rpc(client, f"Bearer {token(settings)}", Origin="https://evil.example", Accept="application/json, text/event-stream").status_code == 403


def test_the_token_opens_only_the_endpoint_and_other_writes_still_need_their_header(client, settings):
    response = client.post("/api/sync", headers={"X-Curator-CSRF": "", "Authorization": f"Bearer {token(settings)}"})
    assert response.status_code == 403


def test_without_a_spotify_account_the_tools_say_so(agent):
    assert "Log in with Spotify" in agent.refused("list_playlists")


# --- reading

def test_searching_and_reading_the_library(library, agent):
    page = agent.call("search_tracks", query="dup", role=["intake"])
    assert page["total"] == 1 and page["tracks"][0]["id"] == "dup" and page["tracks"][0]["curation_status"] == "pending"
    assert agent.call("search_tracks", artist=["T"], limit=5, sort="title", direction="desc")["total"] == 48
    assert agent.call("search_tracks", bpm_min=1)["total"] == 0
    names = agent.call("list_filter_values", filter="artist", find="other-ta")["options"]
    assert [(o["value"], o["count"]) for o in names] == [("other-ta", 5)]
    detail = agent.call("get_track", track_id="dup")
    assert detail["track"]["id"] == "dup" and {p["name"] for p in detail["playlists"]} == {"Inbox", "Second inbox"}


def test_playlists_status_and_settings(library, agent):
    inboxes = agent.call("list_playlists", role="intake")["playlists"]
    assert {"Inbox", "Second inbox"} <= {p["name"] for p in inboxes} and {p["role"] for p in inboxes} == {"intake"}
    status = agent.call("get_status")
    assert status["spotify_connected"] and status["last_sync"]["status"] == "completed" and status["proposals"]["pending"] == 9
    assert agent.call("get_settings")["choices_per_track"] == 3


def test_answers_carry_no_credentials_or_account_ids(library, agent, fake, database):
    with database.session() as db:
        user = db.execute("SELECT * FROM spotify_users").fetchone()
    everything = json.dumps([agent.call(n, **({"track_id": "dup"} if n == "get_track" else {"filter": "artist"} if n == "list_filter_values" else {}))
                             for n in READS])
    for secret in (user["access_token"], user["refresh_token"], agent.token):
        assert secret not in everything
    assert "spotify_user_id" not in everything


# --- deciding

def test_a_decision_is_local_recorded_as_the_agents_and_can_be_taken_back(library, agent, fake):
    writes = len(fake.writes)
    approved = decide(agent, "approve", keep_in_source=True)
    assert (approved["status"], approved["source"]["moves"]) == ("approved", False)
    entry = agent.call("list_decisions")["decisions"][0]
    assert (entry["target"], entry["status"], entry["events"][0]["origin"]) == ("Alpha", "approved", "agent")
    assert decide(agent, "reopen", approved)["status"] == "pending"
    rejected = decide(agent, "reject", reject_scope="track", reject_source="remove")
    assert (rejected["status"], rejected["reject_scope"], rejected["removal"]) == ("rejected", "track", "queued")
    assert len(fake.writes) == writes


def test_approving_into_another_target_answers_with_the_proposal_that_carries_it(library, agent):
    moved = decide(agent, "approve", target_playlist_id=library.ids["Beta"])
    assert (moved["target"], moved["status"]) == ("Beta", "approved")


def test_a_decision_made_in_the_meantime_is_not_overwritten(library, agent):
    card = pick(agent)
    library.decide("dup", "Inbox", "Alpha", status="rejected")
    assert "409" in agent.refused("decide_proposal", proposal_id=card["id"], revision=card["revision"], decision="approve")
    assert library.card("dup", "Inbox", "Alpha")["status"] == "rejected"


def test_roles_and_settings_change_only_what_is_asked(library, agent):
    changed = agent.call("update_playlist", playlist_id=library.ids["Second inbox"], role="archive")
    assert (changed["role"], changed["role_source"]) == ("archive", "manual")
    before = agent.call("get_settings")
    assert agent.call("update_settings", reject_source="remove") == {**before, "reject_source": "remove"}


# --- validation and errors

@pytest.mark.parametrize(("name", "arguments", "says"), [
    ("search_tracks", {"limit": 5000}, "limit"),
    ("search_tracks", {"role": ["inbox"]}, "role"),
    ("search_tracks", {"genere": ["house"]}, "genere"),
    ("get_track", {}, "track_id"),
    ("get_track", {"track_id": "../overview"}, "track_id"),
    ("get_track", {"track_id": "nope"}, "Track not found"),
    ("decide_proposal", {"proposal_id": 1, "decision": "approve"}, "revision"),
    ("decide_proposal", {"proposal_id": 1, "revision": 0, "decision": "reject", "keep_in_source": True}, "only go with approve"),
    ("decide_proposal", {"proposal_id": 1, "revision": 0, "decision": "reopen", "reject_scope": "track"}, "only go with reject"),
    ("decide_proposal", {"proposal_id": 99999, "revision": 0, "decision": "approve"}, "not found"),
    ("update_playlist", {"playlist_id": 1}, "Nothing to change"),
    ("update_settings", {"choices_per_track": 9}, "choices_per_track"),
    ("apply_to_spotify", {}, "plan_token"),
])
def test_wrong_calls_are_explained(library, agent, name, arguments, says):
    assert says in agent.refused(name, **arguments)


def test_an_unexpected_failure_says_nothing_about_the_inside(library, agent, monkeypatch):
    from backend.app import decision_events

    def broken(*_):
        raise RuntimeError("/secret/path")
    monkeypatch.setattr(decision_events, "history", broken)
    text = agent.refused("list_decisions")
    assert "secret" not in text and "log" in text


def test_calls_are_logged_without_their_arguments(library, agent, caplog):
    with caplog.at_level(logging.INFO, logger="curator"):
        agent.call("search_tracks", query="very private words")
    calls = [r for r in caplog.records if r.name == "curator.mcp" and r.message == "tool call"]
    assert [(r.job, r.status) for r in calls] == [("search_tracks", "ok")]
    assert "private" not in " ".join(str(vars(r)) for r in calls)


# --- Spotify: preview, then confirm

def test_an_apply_does_what_its_preview_showed(library, agent, fake):
    assert agent.call("preview_apply")["plan_token"] is None
    decide(agent, "approve")
    decide(agent, "reject", pick(agent, "solo"), reject_source="remove")
    writes = len(fake.writes)
    preview = agent.call("preview_apply")
    assert preview["targets"] == [{"target": "Alpha", "additions": [
        {"title": pick(agent, status="approved")["title"], "artists": "T", "source": "Inbox", "removed_from_source": True}]}]
    assert [r["source"] for r in preview["rejected_removals"]] == ["Inbox"] and len(fake.writes) == writes
    done = agent.call("apply_to_spotify", plan_token=preview["plan_token"])
    assert done["state"] == "done" and (done["result"]["applied"], done["result"]["removed_from_source"]) == (1, 2)
    assert "dup" in fake.playlist_track_ids("ta") and fake.playlist_track_ids("inbox") == []
    assert agent.call("get_status")["agent_jobs"]["apply"] == done
    writes = len(fake.writes)
    assert "changed since the preview" in agent.refused("apply_to_spotify", plan_token=preview["plan_token"])
    assert len(fake.writes) == writes


@pytest.mark.parametrize("change", [
    lambda lib: lib.decide("solo", "Inbox", "Alpha", status="approved"),                      # one more addition
    lambda lib: lib.decide("dup", "Inbox", "Alpha", status="pending"),                        # one less
    lambda lib: lib.decide("dup", "Inbox", "Alpha", keep_in_source=True),                     # a move becomes a copy
    lambda lib: lib.decide("dup", "Inbox", "Alpha", status="pending") and lib.decide("dup", "Inbox", "Beta", status="approved"),
    lambda lib: lib.decide("solo", "Inbox", "Beta", status="rejected", reject_source="remove"),
    lambda lib: lib.client.put("/api/preferences/apply", json={"move": False}),
])
def test_a_plan_that_changed_after_the_preview_is_refused(library, agent, fake, change):
    decide(agent, "approve")
    plan = agent.call("preview_apply")["plan_token"]
    change(library)
    writes = len(fake.writes)
    assert "nothing was written" in agent.refused("apply_to_spotify", plan_token=plan)
    assert len(fake.writes) == writes
    assert agent.call("preview_apply")["plan_token"] != plan


def test_a_made_up_token_writes_nothing(library, agent, fake):
    decide(agent, "approve")
    writes = len(fake.writes)
    assert "nothing was written" in agent.refused("apply_to_spotify", plan_token="yes")
    assert len(fake.writes) == writes


def test_a_sync_that_takes_long_goes_on_and_is_reported_later(library, agent, fake, monkeypatch):
    fake.remote_add("inbox", make_track("late", artists=["T"]))
    monkeypatch.setattr(mcp_server, "TIMEOUT", 0.0)
    assert agent.raw("sync_from_spotify").structured_content["state"] == "running"
    monkeypatch.setattr(mcp_server, "TIMEOUT", 45.0)
    for _ in range(100):
        job = agent.call("get_status")["agent_jobs"]["sync"]
        if job["state"] != "running":
            break
    assert job["state"] == "done" and agent.call("search_tracks", query="late")["total"] == 1
