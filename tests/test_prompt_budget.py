# SPDX-License-Identifier: MIT
"""/ask never hands the model more than its window (wordsworth #653)."""
import io
import json

import pytest

from wordsworth import prompt_budget
from wordsworth.embedder import DeterministicEmbedder
from wordsworth.generator import Answer, GenerationError, OllamaGenerator, Source, _prompt
from wordsworth.prompt_budget import PromptTooLong, fit, tokens
from wordsworth.rag import ask
from wordsworth.search_index import InMemoryIndex


def _words(n: int, tag: str) -> str:
    return " ".join(f"{tag}{i}" for i in range(n))


def _size(query, sources):
    return tokens(_prompt(query, [])) + prompt_budget.TEMPLATE + sum(
        tokens(s.text) + prompt_budget.PER_SOURCE for s in sources)


def test_sources_that_fit_go_in_whole_and_in_order():
    sources = [Source("a", "kort"), Source("b", "ook kort")]
    fitted = fit("vraag", sources, 4096, 512)
    assert fitted.sources == sources
    assert fitted.dropped == [] and fitted.cut is None


def test_the_first_source_that_does_not_fit_is_cut_and_the_rest_dropped():
    sources = [Source("a", _words(300, "a")), Source("b", _words(3000, "b")),
               Source("c", "klein"), Source("d", "ook klein")]
    fitted = fit("vraag", sources, 4096, 512)
    assert [s.document_id for s in fitted.sources] == ["a", "b"]
    assert fitted.sources[0].text == sources[0].text
    assert sources[1].text.startswith(fitted.sources[1].text)
    assert not fitted.sources[1].text.endswith(" ")
    # A smaller, lower-ranked source does not take the place of a cut one.
    assert fitted.cut == "b" and fitted.dropped == ["c", "d"]


def test_what_is_sent_stays_inside_the_window_less_the_answer():
    sources = [Source(f"d{i}", _words(900, f"w{i}")) for i in range(8)]
    for num_ctx, num_predict in ((4096, 512), (2048, 256), (8192, 1024)):
        fitted = fit("waar gaat het besluit over?", sources, num_ctx, num_predict)
        assert _size("waar gaat het besluit over?", fitted.sources) <= num_ctx - num_predict
        assert fitted.estimated_tokens <= num_ctx - num_predict


def test_a_question_too_long_for_the_window_is_refused():
    with pytest.raises(PromptTooLong):
        fit(_words(5000, "q"), [Source("a", "tekst")], 4096, 512)


def test_no_room_for_any_source_is_refused_not_answered_without_sources():
    # The question leaves less than MIN_CUT tokens for the first source.
    room = (4096 - 512 - tokens(_prompt("", [])) - prompt_budget.TEMPLATE
            - prompt_budget.PER_SOURCE - prompt_budget.MIN_CUT // 2)
    question = "x" * int(room * prompt_budget.CHARS_PER_TOKEN)
    with pytest.raises(PromptTooLong):
        fit(question, [Source("a", _words(2000, "a"))], 4096, 512)


def test_no_sources_is_not_an_error():
    assert fit("vraag", [], 4096, 512).sources == []


class Recorder:
    def __init__(self):
        self.seen = []

    def generate(self, query, sources):
        self.seen = list(sources)
        # Cites every retrieved document, the dropped ones too.
        return Answer("x", ["d1", "d2", "d3"])


def test_ask_sends_the_fitted_sources_and_reports_what_was_dropped(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_CTX", "1024")
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_PREDICT", "256")
    emb, idx = DeterministicEmbedder(dim=64), InMemoryIndex()
    for d in ("d1", "d2", "d3"):
        text = f"windpark {_words(400, d)}"
        idx.index(d, text, d, vector=emb.embed([text])[0])
    rec = Recorder()
    answer = ask("windpark", idx, emb, rec, k=3)
    assert _size("windpark", rec.seen) <= 1024 - 256
    assert answer.budget["sources_sent"] == len(rec.seen) < 3
    assert answer.budget["num_ctx"] == 1024
    sent = {s.document_id for s in rec.seen}
    assert set(answer.budget["sources_dropped"]) == {"d1", "d2", "d3"} - sent
    # A citation of anything not sent is dropped by the grounding guard.
    assert set(answer.citations) == sent


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _ollama(monkeypatch, body: dict, seen: list):
    def urlopen(req, timeout):
        seen.append(json.loads(req.data))
        return _Resp(json.dumps(body).encode())
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return OllamaGenerator("http://ollama", "llama3.2:3b", num_predict=512, num_ctx=4096)


def test_num_ctx_is_sent_on_every_call(monkeypatch):
    seen: list = []
    body = {"response": json.dumps({"answer": "a", "citations": [], "samenvatting": "s"}),
            "prompt_eval_count": 100}
    gen = _ollama(monkeypatch, body, seen)
    gen.generate("vraag", [Source("d1", "tekst")])
    gen.summarise("tekst")
    gen.label("prompt")
    assert [r["options"]["num_ctx"] for r in seen] == [4096, 4096, 4096]


@pytest.mark.parametrize("evaluated,fails", [(3584, False), (3585, True), (4096, True)])
def test_a_prompt_evaluated_past_the_window_less_the_answer_fails_loud(
        monkeypatch, evaluated, fails):
    body = {"response": json.dumps({"answer": "a", "citations": ["d1"]}),
            "prompt_eval_count": evaluated}
    gen = _ollama(monkeypatch, body, [])
    if fails:
        with pytest.raises(GenerationError, match="cuts such a prompt"):
            gen.generate("vraag", [Source("d1", "tekst")])
    else:
        assert gen.generate("vraag", [Source("d1", "tekst")]).text == "a"


def test_a_full_window_is_reported_before_a_broken_answer(monkeypatch):
    body = {"response": '{"answer": "afgebr', "prompt_eval_count": 4096}
    with pytest.raises(GenerationError, match="cuts such a prompt"):
        _ollama(monkeypatch, body, []).summarise("tekst")


@pytest.mark.parametrize("num_ctx,num_predict", [(512, 512), (256, 128), (4096, 0), (4096, -1)])
def test_a_window_that_cannot_work_is_a_configuration_error(num_ctx, num_predict):
    with pytest.raises(ValueError) as err:
        fit("vraag", [Source("a", "tekst")], num_ctx, num_predict)
    assert not isinstance(err.value, PromptTooLong)


class NoEmbedder:
    def embed(self, texts):
        raise AssertionError("retrieval ran for a question that cannot fit")


def test_a_question_too_long_is_refused_before_retrieval(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_CTX", "1024")
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_PREDICT", "256")
    with pytest.raises(PromptTooLong):
        ask(_words(1000, "q"), InMemoryIndex(), NoEmbedder(), Recorder(), k=3)


def test_a_later_source_without_useful_room_is_dropped_not_cut():
    first = _words(1, "a") + " " + "x" * int(3300 * prompt_budget.CHARS_PER_TOKEN)
    sources = [Source("a", first), Source("b", _words(500, "b")), Source("c", "klein")]
    fitted = fit("vraag", sources, 4096, 512)
    assert [s.document_id for s in fitted.sources] == ["a"]
    assert fitted.cut is None and fitted.dropped == ["b", "c"]


def test_the_window_setting_is_read_and_checked(monkeypatch):
    from wordsworth.ask_config import ask_settings

    monkeypatch.setenv("WORDSWORTH_LLM_NUM_CTX", "8192")
    assert ask_settings.num_ctx == 8192
    assert OllamaGenerator.from_config().num_ctx == 8192
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_CTX", "100")
    with pytest.raises(ValueError):
        ask_settings.num_ctx


def test_a_generator_with_its_own_window_is_fitted_to_that_window():
    emb, idx = DeterministicEmbedder(dim=64), InMemoryIndex()
    text = f"windpark {_words(3000, 'd')}"
    idx.index("d1", text, "d1", vector=emb.embed([text])[0])
    rec = Recorder()
    rec.num_ctx, rec.num_predict = 1024, 256
    answer = ask("windpark", idx, emb, rec, k=1)
    assert answer.budget["num_ctx"] == 1024 and answer.budget["source_cut"] == "d1"
    assert _size("windpark", rec.seen) <= 1024 - 256


def test_a_non_object_response_is_a_generation_error(monkeypatch):
    with pytest.raises(GenerationError, match="not a JSON object"):
        _ollama(monkeypatch, [], []).generate("vraag", [Source("d1", "tekst")])


def test_the_estimate_is_not_below_what_production_evaluated():
    """The first production /ask over passages: 9,036 characters, evaluated by
    Ollama 0.6.8 as 3,512 tokens with the chat template (2026-12-26)."""
    assert tokens("x" * 9036) + prompt_budget.TEMPLATE >= 3512
