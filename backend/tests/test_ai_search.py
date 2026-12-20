# -*- coding: utf-8 -*-
"""ИИ-поиск с заглушкой клиента OpenAI: сеть не используется."""
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import APIError, APITimeoutError

from app import ai_search
from app.routers import ai_search as ai_router

REQ = httpx.Request("POST", "http://provider.test/v1/chat/completions")


def tool_call(call_id, keywords, name="search_cards", raw=None):
    args = raw if raw is not None else json.dumps({"keywords": keywords}, ensure_ascii=False)
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=args))


def reply(content=None, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))])


def final(results, message="Нашёл", terms=("робот",)):
    return reply(json.dumps({"message": message, "terms": list(terms), "results": results}, ensure_ascii=False))


class FakeClient:
    """Отвечает по сценарию: элементы — ответы или исключения. Запоминает вызовы."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def catalog(make):
    cyber, bio = make.faculty("Факультет кибернетики"), make.faculty("Факультет биотехнологий")
    return {
        "cv": make.card(cyber, "Компьютерное зрение", summary="Распознавание объектов роботом", tags=["компьютерное зрение", "робот"]),
        "bio": make.card(bio, "Биосенсор воды", summary="Анализ воды", tags=["экология"]),
        "draft": make.card(cyber, "Секретный робот", status="draft", summary="Не опубликовано", tags=["робот"]),
    }


@pytest.fixture
def use_client(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "  'sk-test-key'  ")

    def install(*script):
        fake = FakeClient(script)
        monkeypatch.setattr(ai_search, "create_client", lambda api_key: fake)
        return fake

    return install


# ---------------------------------------------------------------- ai_search(): цикл инструмента
def test_tool_loop_then_final_answer(db, catalog, use_client):
    fake = use_client(
        reply(content=None, tool_calls=[tool_call("c1", "компьютерное зрение")]),
        final([{"card_id": catalog["cv"].id, "reason": "видит окружение"}]),
    )
    result = ai_search.ai_search("нужен робот", db)
    assert result["results"] == [{"card_id": catalog["cv"].id, "reason": "видит окружение"}]
    assert len(fake.calls) == 2
    # результат инструмента вернулся модели: только опубликованные карточки
    tool_msg = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"][0]
    found = json.loads(tool_msg["content"])
    assert tool_msg["tool_call_id"] == "c1" and [f["id"] for f in found] == [catalog["cv"].id]
    assistant = [m for m in fake.calls[1]["messages"] if m["role"] == "assistant"][0]
    assert assistant["content"] == "" and assistant["tool_calls"][0]["function"]["name"] == "search_cards"
    # в системный промпт попали факультеты и теги каталога
    system = fake.calls[0]["messages"][0]["content"]
    assert "Факультет кибернетики" in system and "компьютерное зрение" in system and "секрет" not in system.lower()


def test_tool_can_filter_by_faculty_and_survives_bad_arguments(db, catalog, use_client):
    fake = use_client(
        reply(tool_calls=[tool_call("a", "", raw='{"keywords": "воды", "faculty": "биотех"}'), tool_call("b", "", raw="{not json")]),
        final([]),
    )
    ai_search.ai_search("вода", db)
    tools = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"]
    assert [f["id"] for f in json.loads(tools[0]["content"])] == [catalog["bio"].id]
    assert json.loads(tools[1]["content"]) == []  # битый JSON аргументов = пустой запрос, а не падение


def test_loop_gives_up_after_max_iterations(db, catalog, use_client):
    use_client(*[reply(tool_calls=[tool_call(f"c{i}", "робот")]) for i in range(ai_search.MAX_TOOL_ITERATIONS)])
    result = ai_search.ai_search("робот", db)
    assert result["results"] == [] and "переформулировать" in result["message"]


def test_requires_api_key(db, monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    assert ai_search.ai_available() is False
    with pytest.raises(RuntimeError):
        ai_search.ai_search("x", db)


def test_client_factory_receives_settings(monkeypatch):
    seen = {}
    monkeypatch.setattr(ai_search, "OpenAI", lambda **kw: seen.update(kw) or "client")
    monkeypatch.setattr(ai_search, "AI_TIMEOUT_SECONDS", 7.5)
    assert ai_search.create_client("k") == "client"
    assert seen["api_key"] == "k" and seen["timeout"] == 7.5 and seen["max_retries"] == 1


def test_api_key_is_cleaned(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", ' "abc\n" ')
    assert ai_search._api_key() == "abc"
    assert ai_search._describe_key("abc") == "длина 3"  # часть ключа в журнал не попадает


# ---------------------------------------------------------------- перебор моделей
def test_fallback_models_tried_in_order(db, catalog, use_client, monkeypatch):
    monkeypatch.setattr(ai_search, "AI_MODEL", "main")
    monkeypatch.setattr(ai_search, "AI_FALLBACK_MODELS", ["second", "third"])
    fake = use_client(APIError("429", REQ, body=None), APIError("503", REQ, body=None), final([]))
    ai_search.ai_search("x", db)
    assert [c["model"] for c in fake.calls] == ["main", "second", "third"]


def test_all_models_fail_raises_last_error(db, catalog, use_client, monkeypatch):
    monkeypatch.setattr(ai_search, "AI_FALLBACK_MODELS", ["second"])
    use_client(APIError("first", REQ, body=None), APIError("last", REQ, body=None))
    with pytest.raises(APIError, match="last"):
        ai_search.ai_search("x", db)


def test_timeout_counts_as_provider_failure(db, catalog, use_client):
    use_client(APITimeoutError(request=REQ))
    with pytest.raises(APIError):
        ai_search.ai_search("x", db)


def test_non_provider_errors_are_not_swallowed_by_model_loop(db, catalog, use_client):
    use_client(ValueError("bug"))
    with pytest.raises(ValueError):
        ai_search.ai_search("x", db)


# ---------------------------------------------------------------- разбор ответа
@pytest.mark.parametrize("raw,expected_results", [
    ('```json\n{"message":"m","terms":["a"],"results":[{"card_id":"7","reason":"r"}]}\n```', 1),
    ('{"message":"m","results":[{"card_id":"abc"},{"reason":"no id"},"junk",{"card_id":3}]}', 1),
    ('{"message":"m","results":null}', 0),
])
def test_parse_final_json_variants(raw, expected_results):
    assert len(ai_search._parse_final_json(raw)["results"]) == expected_results


def test_parse_final_json_non_json_shows_text_without_cards():
    out = ai_search._parse_final_json("Ничего подходящего, извините")
    assert out == {"message": "Ничего подходящего, извините", "terms": [], "results": []}
    assert ai_search._parse_final_json("")["message"].startswith("Не удалось разобрать")
    assert ai_search._parse_final_json("[1, 2]")["results"] == []
    assert ai_search._parse_final_json(None)["results"] == []


def test_parse_final_json_limits_results_and_terms():
    raw = json.dumps({"message": "m", "terms": [f"t{i}" for i in range(30)] + [{"x": 1}],
                      "results": [{"card_id": i} for i in range(20)]})
    out = ai_search._parse_final_json(raw)
    assert len(out["results"]) == ai_search.MAX_RESULTS and len(out["terms"]) == 12


# ---------------------------------------------------------------- keyword_search
def test_keyword_search_fallback_mode(db, catalog):
    out = ai_search.keyword_search("распознавание объектов", db)
    assert out["results"][0]["card_id"] == catalog["cv"].id
    assert catalog["draft"].id not in [r["card_id"] for r in out["results"]]
    assert out["message"].startswith("Показан поиск")
    empty = ai_search.keyword_search("квантовая гравитация", db)
    assert empty["results"] == [] and "ничего не найдено" in empty["message"]


# ---------------------------------------------------------------- эндпоинт
def test_endpoint_without_key_uses_keywords(client, catalog):
    r = client.post("/ai-search/", json={"query": "компьютерное зрение"})
    body = r.json()
    assert r.status_code == 200 and body["mode"] == "keywords"
    assert body["results"][0]["card"]["id"] == catalog["cv"].id
    assert not body["message"].startswith(ai_router.FALLBACK_NOTE)


def test_endpoint_ai_mode_drops_invented_and_unpublished_ids(client, catalog, use_client):
    use_client(final([
        {"card_id": catalog["cv"].id, "reason": "подходит"},
        {"card_id": 424242, "reason": "выдуманный"},
        {"card_id": catalog["draft"].id, "reason": "черновик"},
    ], message="Вот что нашлось", terms=["зрение"]))
    body = client.post("/ai-search/", json={"query": "нужен робот"}).json()
    assert body["mode"] == "ai" and body["message"] == "Вот что нашлось" and body["terms"] == ["зрение"]
    assert [i["card"]["id"] for i in body["results"]] == [catalog["cv"].id]
    assert body["results"][0]["reason"] == "подходит"


def test_endpoint_provider_failure_falls_back_with_note(client, catalog, use_client):
    use_client(APIError("boom", REQ, body=None))
    body = client.post("/ai-search/", json={"query": "компьютерное зрение"}).json()
    assert body["mode"] == "keywords" and body["message"].startswith(ai_router.FALLBACK_NOTE)
    assert body["results"][0]["card"]["id"] == catalog["cv"].id


def test_endpoint_timeout_falls_back(client, catalog, use_client):
    use_client(APITimeoutError(request=REQ))
    assert client.post("/ai-search/", json={"query": "вода"}).json()["mode"] == "keywords"


def test_endpoint_unexpected_error_still_falls_back(client, catalog, use_client):
    use_client(RuntimeError("anything"))
    assert client.post("/ai-search/", json={"query": "вода"}).json()["mode"] == "keywords"


def test_endpoint_validation(client):
    assert client.post("/ai-search/", json={"query": ""}).status_code == 422
    assert client.post("/ai-search/", json={"query": "x" * 501}).status_code == 422
    assert client.post("/ai-search/", json={"query": "   "}).status_code == 400
    assert client.post("/ai-search/", json={}).status_code == 422
