"""Unit tests for LLMClient local Ollama support and provider routing."""

import os
import sys
import types
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from LLM_Interface.LLMClient import LLMClient


def _install_fake_openai(monkeypatch, captured_calls, stream_chunks=None):
    """Install a lightweight fake openai module in sys.modules."""

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured_calls.append(kwargs)
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **req_kwargs: iter(stream_chunks or [])
                )
            )

    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)


def test_ollama_via_env_override_uses_default_localhost(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)

    calls = []
    _install_fake_openai(monkeypatch, calls)

    client = LLMClient("qwen2.5-coder:7b")

    assert client.provider == "ollama"
    assert client.request_model == "qwen2.5-coder:7b"
    assert calls == [{"base_url": "http://127.0.0.1:11434/v1", "api_key": "ollama"}]


def test_local_alias_resolves_to_ollama(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "local")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    calls = []
    _install_fake_openai(monkeypatch, calls)

    client = LLMClient("qwen3:8b")

    assert client.provider == "ollama"
    assert client.request_model == "qwen3:8b"


@pytest.mark.parametrize("model_input", ["ollama/qwen2.5-coder:7b", "ollama:qwen2.5-coder:7b"])
def test_ollama_prefix_auto_detected_and_stripped(monkeypatch, model_input):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    calls = []
    _install_fake_openai(monkeypatch, calls)

    client = LLMClient(model_input)

    assert client.provider == "ollama"
    assert client.request_model == "qwen2.5-coder:7b"
    assert calls == [{"base_url": "http://127.0.0.1:11434/v1", "api_key": "ollama"}]


def test_ollama_base_url_normalizes_missing_v1(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/")

    calls = []
    _install_fake_openai(monkeypatch, calls)

    LLMClient("ollama/qwen2.5-coder:7b")

    assert calls == [{"base_url": "http://127.0.0.1:11434/v1", "api_key": "ollama"}]


def test_ollama_generate_content_handles_empty_choices_chunks(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")

    chunks = [
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="module "))]),
        SimpleNamespace(choices=[]),
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="top();"))]),
    ]
    calls = []
    _install_fake_openai(monkeypatch, calls, stream_chunks=chunks)

    client = LLMClient("qwen2.5-coder:7b")
    content, token_count = client.generate_content("prompt", "system")

    assert content == "module top();"
    assert token_count == 2


def test_ollama_verbose_streams_reasoning_and_response(monkeypatch, capsys):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    chunks = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        reasoning_content="private reasoning text",
                    )
                )
            ]
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content="module top();",
                        reasoning_content=None,
                    )
                )
            ]
        ),
    ]
    calls = []
    _install_fake_openai(monkeypatch, calls, stream_chunks=chunks)

    client = LLMClient("qwen3.6:35b-a3b")
    saved_reasoning = []
    content, _ = client.generate_content(
        "prompt",
        "system",
        verbose=True,
        reasoning_callback=saved_reasoning.append,
    )

    output = capsys.readouterr().out
    assert content == "module top();"
    assert "[LLM] Reasoning:" in output
    assert "private reasoning text" in output
    assert "module top();" in output
    assert "".join(saved_reasoning) == "private reasoning text"
    metrics = client.last_generation_metrics
    assert metrics["reasoning_token_count_estimate"] == 3
    assert metrics["response_token_count_estimate"] == 2
    assert metrics["reasoning_time_s"] >= 0
    assert metrics["response_generation_time_s"] >= 0


def test_repetition_guard_retries_once_with_forced_design_prompt(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_THINK", "true")
    monkeypatch.setenv("OLLAMA_THINK_LEVEL", "low")
    repeated_reasoning = [
        "Wait, I'll just use a ",
        "case statement. Wait, I'll just ",
        "use a case statement. Wait, I'll just use a case statement.",
        "Wait, I'll just use a case statement.",
    ]

    def reasoning_chunk(text):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content=None, reasoning_content=text)
                )
            ]
        )

    response_chunk = SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(
                    content="// Start Verilog Design\nmodule top(); endmodule",
                    reasoning_content=None,
                )
            )
        ]
    )

    class FakeStream:
        def __init__(self, chunks):
            self._chunks = iter(chunks)
            self.closed = False
            self.consumed = 0

        def __iter__(self):
            return self

        def __next__(self):
            chunk = next(self._chunks)
            self.consumed += 1
            return chunk

        def close(self):
            self.closed = True

    first_stream = FakeStream(
        [reasoning_chunk(text) for text in repeated_reasoning]
    )
    fallback_stream = FakeStream([response_chunk])
    streams = [first_stream, fallback_stream]
    requests = []

    class FakeOpenAI:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **request: (
                        requests.append(request) or streams.pop(0)
                    )
                )
            )

    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    client = LLMClient("qwen3.6:35b-a3b")
    saved_reasoning = []
    content, _ = client.generate_content(
        "design prompt",
        "design system prompt",
        force_generation_on_repetition=True,
        reasoning_callback=saved_reasoning.append,
    )

    assert content == "// Start Verilog Design\nmodule top(); endmodule"
    assert len(requests) == 2
    assert requests[0]["reasoning_effort"] == "low"
    assert requests[1]["reasoning_effort"] == "none"
    assert first_stream.closed is True
    assert first_stream.consumed == 3
    assert fallback_stream.closed is True
    assert "repeated itself" in requests[1]["messages"][0]["content"]
    assert "Do not include reasoning" in requests[1]["messages"][0]["content"]
    assert client.last_stopped_repetition is True
    assert client.last_reasoning_content.startswith(
        "Wait, I'll just use a case statement."
    )
    assert "Repetition guard stopped the stream" in client.last_reasoning_content
    assert "Repetition guard stopped the stream" in "".join(saved_reasoning)
    assert client.last_generation_metrics["reasoning_token_count_estimate"] == 21


def test_repetition_guard_stops_a_loop_in_generated_response(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_THINK", "true")
    monkeypatch.setenv("OLLAMA_THINK_LEVEL", "low")

    def chunk(content=None, reasoning=None):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=content,
                        reasoning_content=reasoning,
                    )
                )
            ]
        )

    class FakeStream:
        def __init__(self, chunks):
            self._chunks = iter(chunks)
            self.closed = False
            self.consumed = 0

        def __iter__(self):
            return self

        def __next__(self):
            item = next(self._chunks)
            self.consumed += 1
            return item

        def close(self):
            self.closed = True

    repeated_reasoning = "Wait, I'll just use a case statement. "
    initial_stream = FakeStream(
        [chunk(reasoning=repeated_reasoning) for _ in range(3)]
    )
    repeated_comment = (
        "// I should consider this design carefully before writing the RTL.\n"
    )
    design_stream = FakeStream(
        [chunk(content=repeated_comment) for _ in range(4)]
    )
    streams = [initial_stream, design_stream]
    requests = []

    class FakeOpenAI:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **request: (
                        requests.append(request) or streams.pop(0)
                    )
                )
            )

    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    client = LLMClient("qwen3.6:35b-a3b")
    content, _ = client.generate_content(
        "design prompt",
        "design system prompt",
        force_generation_on_repetition=True,
    )

    assert content == repeated_comment * 3
    assert client.last_stopped_repetition is True
    assert len(requests) == 2
    assert initial_stream.closed is True
    assert design_stream.closed is True
    assert design_stream.consumed == 3


def test_existing_openai_and_invalid_provider_behavior(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    calls = []
    _install_fake_openai(monkeypatch, calls)

    client = LLMClient("gpt-4o")
    assert client.provider == "openai"
    assert calls == [{"api_key": "test-key"}]

    monkeypatch.setenv("LLM_PROVIDER", "unknown-provider")
    with pytest.raises(ValueError, match="Unsupported LLM_PROVIDER"):
        LLMClient("gpt-4o")


def test_ollama_think_sets_reasoning_effort(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("OLLAMA_THINK_LEVEL", raising=False)

    captured_requests = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **req_kwargs: (captured_requests.append(req_kwargs) or iter([]))
                )
            )

    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    client = LLMClient("qwen3.6:35b-a3b")

    monkeypatch.setenv("OLLAMA_THINK", "false")
    client.generate_content("prompt", "system", max_tokens=12345)
    assert captured_requests[-1]["reasoning_effort"] == "none"
    assert captured_requests[-1]["max_tokens"] == 12345

    monkeypatch.setenv("OLLAMA_THINK", "true")
    client.generate_content("prompt", "system", max_tokens=54321)
    assert captured_requests[-1]["reasoning_effort"] == "low"
    assert captured_requests[-1]["max_tokens"] == 54321

    monkeypatch.setenv("OLLAMA_THINK_LEVEL", "medium")
    client.generate_content("prompt", "system", max_tokens=54321)
    assert captured_requests[-1]["reasoning_effort"] == "medium"

    monkeypatch.setenv("OLLAMA_THINK", "false")
    client.generate_content("prompt", "system", max_tokens=54321)
    assert captured_requests[-1]["reasoning_effort"] == "none"


def test_resolve_debug_dir_and_pipeline_logger(tmp_path, monkeypatch):
    from utils import PipelineLogger, resolve_debug_dir

    base = tmp_path / "Tests"
    base.mkdir()

    monkeypatch.delenv("LAMDA_DEBUG", raising=False)
    assert resolve_debug_dir(str(base)) is None

    monkeypatch.setenv("LAMDA_DEBUG", "1")
    assert resolve_debug_dir(str(base)) == str(base / "debug")
    assert resolve_debug_dir(str(base), cli_override="0") is None
    assert resolve_debug_dir(str(base), cli_override="custom_dbg") == str(base / "custom_dbg")

    design_file = tmp_path / "adder.v"
    design_file.write_text("module adder; endmodule\n", encoding="utf-8")

    logger = PipelineLogger(str(base), debug_dir=str(base / "debug"), model="test-model")
    logger.record_stage("01_design_generation", "PASSED")
    logger.record_stage_duration("01_design_generation", 1.0)
    logger.record_llm_attempt("01_design_generation", 0.5, 50)
    logger.record_stage("05_simulation", "FAILED")
    logger.record_stage_duration("05_simulation", 2.0)
    logger.log_llm("01_design_generation", 1, "prompt", "response")
    logger.write_summary(design_name="adder", design_file=str(design_file))

    assert (base / "output" / "summary.txt").is_file()
    summary = (base / "output" / "summary.txt").read_text(encoding="utf-8")
    assert "01_design_generation: PASSED" in summary
    assert "05_simulation: FAILED" in summary
    assert "Total Pipeline Time:" in summary
    assert "total=1.00s | attempts=1 | llm_time=0.50s | tokens=50 | tokens/s=100.00" in summary
    assert "total=2.00s | attempts=0" in summary
    assert (base / "output" / "adder.v").is_file()
    assert (base / "debug" / "01_design_generation" / "attempt_1_prompt.txt").is_file()
    assert (base / "debug" / "01_design_generation" / "attempt_1_response.txt").is_file()
