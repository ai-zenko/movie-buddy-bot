import asyncio
import json

import pytest
from anthropic.types.beta import BetaMessage

from bot.brain import Brain
from bot.db import Store
from bot.main import split_message
from bot.tools import ToolError, run_tool


class FakeTMDB:
    async def search(self, query, kind="any", year=None):
        return [{"tmdb_id": 70523, "kind": "tv", "title": "Темрява", "year": 2017}]


def msg(content, stop_reason):
    return BetaMessage.model_validate({
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    })


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(json.loads(json.dumps(kwargs["messages"])))
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.beta = type("B", (), {})()
        self.beta.messages = FakeMessages(responses)


@pytest.fixture
def store():
    return Store(":memory:")


def test_profile_and_upsert(store):
    assert "порожній" in store.profile_text(1)
    store.save_title(1, 70523, "tv", "Темрява", 2017, "liked", None, "часові петлі")
    store.save_title(1, 70523, "tv", "Темрява", 2017, "loved", 10, None)
    [t] = store.titles(1)
    assert (t["status"], t["rating"], t["note"]) == ("loved", 10, "часові петлі")
    store.add_preference(1, "є Netflix")
    text = store.profile_text(1)
    assert "tv:70523 Темрява (2017)" in text and "є Netflix" in text
    assert store.titles(2) == []


def test_save_title_validation(store):
    with pytest.raises(ValueError):
        store.save_title(1, 1, "movie", "X", None, "great", None, None)


def test_run_tool_errors(store):
    async def go():
        with pytest.raises(ToolError):
            await run_tool("save_title", {"tmdb_id": 1}, user_id=1, store=store, tmdb=FakeTMDB())
        with pytest.raises(ToolError):
            await run_tool("nope", {}, user_id=1, store=store, tmdb=FakeTMDB())
        with pytest.raises(ToolError):
            await run_tool("save_title", {"tmdb_id": 1, "kind": "movie", "title": "X",
                                          "status": "loved", "rating": 42},
                           user_id=1, store=store, tmdb=FakeTMDB())
    asyncio.run(go())


def test_brain_tool_loop(store):
    brain = Brain(store, FakeTMDB(), "claude-opus-5-5", "medium")
    brain.client = FakeClient([
        msg([{"type": "thinking", "thinking": "", "signature": "sig"},
             {"type": "tool_use", "id": "tu_1", "name": "search_titles", "input": {"query": "Dark"}},
             {"type": "tool_use", "id": "tu_2", "name": "save_title",
              "input": {"tmdb_id": 70523, "kind": "tv", "title": "Темрява", "status": "loved"}}],
            "tool_use"),
        msg([{"type": "text", "text": "Раджу <b>1899</b>"}], "end_turn"),
    ])
    answer = asyncio.run(brain.reply(1, "Обожнюю Dark"))
    assert answer == "Раджу <b>1899</b>"
    assert store.titles(1)[0]["status"] == "loved"

    second_call = brain.client.beta.messages.calls[1]
    assert "<profile>" in second_call[0]["content"]
    assert second_call[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    results = second_call[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["tu_1", "tu_2"]
    assert len(store.load_conversation(1)) == 4

    # Next message continues the same conversation without re-sending the profile.
    brain.client = FakeClient([msg([{"type": "text", "text": "ок"}], "end_turn")])
    asyncio.run(brain.reply(1, "дякую"))
    call = brain.client.beta.messages.calls[0]
    assert call[-1] == {"role": "user", "content": "дякую"}
    assert len(call) == 5


def test_split_message():
    text = ("абзац\n\n" * 2000)
    parts = split_message(text, limit=100)
    assert all(len(p) <= 100 for p in parts)
    assert "".join(parts).count("абзац") == 2000


def test_tools_without_tmdb():
    from bot.tools import tools_for
    names = [t["name"] for t in tools_for(False)]
    assert "web_search" in names and "search_titles" not in names and "save_title" in names
    assert "search_titles" in [t["name"] for t in tools_for(True)]


def test_save_title_without_tmdb_id(store):
    store.save_title(1, 0, "movie", "Інтерстеллар", 2014, "loved", None, None)
    store.save_title(1, 0, "movie", "Інтерстеллар", 2014, "liked", 8, None)
    [t] = store.titles(1)
    assert t["tmdb_id"] < 0 and t["status"] == "liked"
    assert store.remove_title(1, t["tmdb_id"], "movie")


def test_brain_pause_turn_without_tmdb(store):
    brain = Brain(store, None, "claude-opus-5-5", "medium")
    brain.client = FakeClient([
        msg([{"type": "text", "text": "Шукаю..."}], "pause_turn"),
        msg([{"type": "text", "text": "Готово"}], "end_turn"),
    ])
    assert asyncio.run(brain.reply(1, "що нового?")) == "Готово"
    assert len(brain.client.beta.messages.calls) == 2


def test_connector_app(monkeypatch):
    from starlette.testclient import TestClient
    from connector import server

    monkeypatch.setenv("CONNECTOR_TOKEN", "t" * 20)
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
    with TestClient(server.create_app()) as client:
        assert client.post("/mcp", json={}, headers=headers).status_code == 404
        r = client.post("/" + "t" * 20, headers=headers,
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = {t["name"] for t in r.json()["result"]["tools"]}
        assert names == {"search_titles", "get_title_details", "discover_titles", "get_trending"}

    monkeypatch.setenv("CONNECTOR_TOKEN", "short")
    with pytest.raises(RuntimeError):
        server.create_app()
