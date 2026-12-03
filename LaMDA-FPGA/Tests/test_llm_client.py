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
    client.generate_content("prompt", "system")
    assert captured_requests[-1]["reasoning_effort"] == "none"

    monkeypatch.setenv("OLLAMA_THINK", "true")
    client.generate_content("prompt", "system")
    assert captured_requests[-1]["reasoning_effort"] == "medium"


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
