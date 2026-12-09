"""
Core LLM Interface classes for different model providers.
Handles the low-level interaction with OpenAI and Google Gemini APIs.
"""

import os
import re
import time
from typing import Callable


class _RepetitionDetected(Exception):
    def __init__(self, content, token_count):
        super().__init__("Repeated stream pattern detected.")
        self.content = content
        self.token_count = token_count


class _RepetitionGuard:
    _MIN_PATTERN_TOKENS = 6
    _MAX_PATTERN_TOKENS = 32
    _REPETITION_COUNT = 3

    def __init__(self):
        self._tokens = []
        self._pending_text = ""

    def add(self, text):
        combined = self._pending_text + text.lower()
        matches = list(re.finditer(r"[a-z0-9_']+", combined))
        tokens = [match.group() for match in matches]
        if (
            matches
            and matches[-1].end() == len(combined)
            and (combined[-1].isalnum() or combined[-1] in "_'")
        ):
            self._pending_text = matches[-1].group()
            tokens.pop()
        else:
            self._pending_text = ""

        self._tokens.extend(tokens)
        max_window = self._MAX_PATTERN_TOKENS * self._REPETITION_COUNT
        if len(self._tokens) > max_window:
            self._tokens = self._tokens[-max_window:]

        max_pattern = min(
            self._MAX_PATTERN_TOKENS,
            len(self._tokens) // self._REPETITION_COUNT,
        )
        for pattern_size in range(self._MIN_PATTERN_TOKENS, max_pattern + 1):
            repeated_size = pattern_size * self._REPETITION_COUNT
            pattern_start = len(self._tokens) - repeated_size
            first = self._tokens[pattern_start:pattern_start + pattern_size]
            second = self._tokens[
                pattern_start + pattern_size:pattern_start + 2 * pattern_size
            ]
            third = self._tokens[pattern_start + 2 * pattern_size:]
            if first == second == third:
                return True
        return False


class LLMClient:
    """Unified interface for different LLM providers."""
    
    def __init__(self, model_name=None):
        self.model_name = model_name or os.getenv("LLM_MODEL", "gpt-4o")
        self.request_model = self.model_name
        self.client = None
        self.provider = None
        self.last_reasoning_content = ""
        self.last_token_count = 0
        self.last_generation_metrics = {}
        self.last_stopped_repetition = False
        self._setup_client()

    def _is_openai_family_model(self):
        """Return True for OpenAI-family models that should use OPENAI_API_KEY."""
        model_lower = self.model_name.lower()
        return (
            model_lower.startswith("gpt-")
            or model_lower.startswith("chatgpt-")
            or model_lower.startswith("o3")
            or model_lower.startswith("o4")
            or model_lower.startswith("o-")
        )

    def _get_provider(self):
        """Resolve provider from env override or model naming."""
        provider_override = os.getenv("LLM_PROVIDER", "").strip().lower()
        if provider_override:
            if provider_override == "local":
                return "ollama"
            if provider_override not in {"openai", "gemini", "openrouter", "ollama"}:
                raise ValueError(
                    "Unsupported LLM_PROVIDER. Use one of: openai, gemini, openrouter, ollama."
                )
            return provider_override

        model_lower = self.model_name.lower()

        if model_lower.startswith("ollama/") or model_lower.startswith("ollama:"):
            return "ollama"
        if model_lower.startswith("gemini-"):
            return "gemini"
        if model_lower.startswith("o1"):
            return "openrouter"
        if self._is_openai_family_model():
            return "openai"
        return "openrouter"

    def _setup_client(self):
        """Initialize the appropriate client based on model name."""
        self.provider = self._get_provider()
        self.request_model = self.model_name
        if self.provider == "openai":
            self._setup_openai_client()
        elif self.provider == "gemini":
            self._setup_gemini_client()
        elif self.provider == "openrouter":
            self._setup_openrouter_client()
        elif self.provider == "ollama":
            self._setup_ollama_client()
        else:
            raise ValueError(f"Unsupported model: {self.model_name}")
    
    def _setup_openai_client(self):
        """Setup OpenAI client."""
        from openai import OpenAI
        
        openai_api_key = os.getenv("OPENAI_API_KEY")
        if openai_api_key is None:
            raise ValueError("API key not found. Please set the OPENAI_API_KEY environment variable.")
        self.client = OpenAI(api_key=openai_api_key)

    def _setup_openrouter_client(self):
        """Setup OpenRouter client via OpenAI-compatible API."""
        from openai import OpenAI

        openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
        if openrouter_api_key is None:
            raise ValueError(
                "API key not found. Please set the OPENROUTER_API_KEY environment variable."
            )

        base_url = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
        self.client = OpenAI(base_url=base_url, api_key=openrouter_api_key)

    def _setup_ollama_client(self):
        """Setup local Ollama client via its OpenAI-compatible API."""
        from openai import OpenAI

        for prefix in ("ollama/", "ollama:"):
            if self.request_model.lower().startswith(prefix):
                self.request_model = self.request_model[len(prefix):]
                break

        raw_base_url = (
            os.getenv("OLLAMA_BASE_URL")
            or os.getenv("LLM_BASE_URL")
            or "http://127.0.0.1:11434/v1"
        ).strip().rstrip("/")
        if not raw_base_url.endswith("/v1"):
            raw_base_url = f"{raw_base_url}/v1"

        api_key = os.getenv("OLLAMA_API_KEY", "ollama")
        self.client = OpenAI(base_url=raw_base_url, api_key=api_key)
    
    def _setup_gemini_client(self):
        """Setup Gemini client."""
        from google import genai
        from google.genai import types
        
        gemini_api_key = os.getenv("GEMINI_API_KEY")
        if gemini_api_key is None:
            raise ValueError("API key not found. Please set the GEMINI_API_KEY environment variable.")
        self.client = genai.Client()
        self.genai_types = types
    
    def generate_content(
        self, prompt, system_prompt, max_tokens=1024, temperature=0.7, top_p=1.0,
        verbose=False, reasoning_callback: Callable[[str], None] | None = None,
        force_generation_on_repetition=False,
    ):
        """Generate content using the appropriate model."""
        self.last_generation_metrics = {}
        self.last_stopped_repetition = False
        if self.provider in {"openai", "openrouter", "ollama"}:
            reasoning_repetition_guard = (
                _RepetitionGuard()
                if force_generation_on_repetition
                else None
            )
            response_repetition_guard = (
                _RepetitionGuard()
                if force_generation_on_repetition
                else None
            )
            try:
                return self._generate_openai_content(
                    prompt, system_prompt, max_tokens, temperature, top_p, verbose,
                    reasoning_callback, reasoning_repetition_guard,
                    response_repetition_guard,
                )
            except _RepetitionDetected:
                first_reasoning = self.last_reasoning_content
                first_metrics = self.last_generation_metrics
                self.last_stopped_repetition = True
                fallback_marker = (
                    "\n\n[Repetition guard stopped the stream; requesting design output.]\n\n"
                )
                if reasoning_callback is not None:
                    reasoning_callback(fallback_marker)
                fallback_system_prompt = (
                    f"{system_prompt.rstrip()}\n\n"
                        "The previous generation stream was stopped because it "
                        "repeated itself. Do not continue or restate that output. "
                    "Immediately make one best-effort attempt to generate the "
                        "requested design and follow the required output format exactly. "
                        "Do not include reasoning, self-talk, TODOs, or explanations in "
                        "comments; keep the module body to synthesizable design code."
                )
                if verbose:
                    print(
                        "\n[LLM] Repetition detected; forcing one design-generation attempt.",
                        flush=True,
                    )

                fallback_reasoning_guard = _RepetitionGuard()
                fallback_response_guard = _RepetitionGuard()
                try:
                    try:
                        result = self._generate_openai_content(
                            prompt,
                            fallback_system_prompt,
                            max_tokens,
                            temperature,
                            top_p,
                            verbose,
                            reasoning_callback,
                            fallback_reasoning_guard,
                            fallback_response_guard,
                            force_design_generation=True,
                        )
                    except _RepetitionDetected as repetition:
                        result = repetition.content, repetition.token_count
                    return result
                finally:
                    fallback_reasoning = self.last_reasoning_content
                    fallback_metrics = self.last_generation_metrics
                    self.last_reasoning_content = (
                        first_reasoning + fallback_marker + fallback_reasoning
                    )
                    self.last_generation_metrics = self._combine_generation_metrics(
                        first_metrics, fallback_metrics
                    )
        elif self.provider == "gemini":
            return self._generate_gemini_content(
                prompt, system_prompt, max_tokens, temperature, top_p, verbose
            )
    
    def _generate_openai_content(
        self, prompt, system_prompt, max_tokens, temperature, top_p, verbose=False,
        reasoning_callback=None, reasoning_repetition_guard=None,
        response_repetition_guard=None, force_design_generation=False,
    ):
        """Generate content using OpenAI-compatible models."""
        request = {
            "model": self.request_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "stream": True,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
        }
        if self.provider == "ollama":
            if force_design_generation:
                reasoning_effort = "none"
            else:
                think = (
                    os.getenv("OLLAMA_THINK", "true")
                    .strip()
                    .strip('"')
                    .strip("'")
                    .lower()
                    in {"1", "true", "yes", "on"}
                )
                if think:
                    reasoning_effort = os.getenv("OLLAMA_THINK_LEVEL", "low").strip()
                    if not reasoning_effort:
                        raise ValueError("OLLAMA_THINK_LEVEL must not be empty.")
                else:
                    reasoning_effort = "none"
            request["reasoning_effort"] = reasoning_effort

        content_parts = []
        reasoning_parts = []
        started_at = time.monotonic()
        first_response_at = None
        last_stream_output = None
        stream = None
        if verbose:
            print("[LLM] Sending request; waiting for streamed output...", flush=True)
        try:
            stream = self.client.chat.completions.create(**request)
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                content = delta.content or ""
                reasoning = (
                    getattr(delta, "reasoning_content", None)
                    or getattr(delta, "reasoning", None)
                    or ""
                )
                if reasoning:
                    reasoning_parts.append(reasoning)
                    if reasoning_callback is not None:
                        reasoning_callback(reasoning)
                    if verbose:
                        if last_stream_output != "reasoning":
                            if last_stream_output is not None:
                                print()
                            print("[LLM] Reasoning:", flush=True)
                            last_stream_output = "reasoning"
                        print(reasoning, end="", flush=True)
                    if (
                        reasoning_repetition_guard is not None
                        and reasoning_repetition_guard.add(reasoning)
                    ):
                        if verbose:
                            print(
                                "\n[LLM] Repetition guard stopped the reasoning stream.",
                                flush=True,
                            )
                        content_so_far = "".join(content_parts)
                        raise _RepetitionDetected(
                            content_so_far, len(content_so_far.split())
                        )
                if content:
                    if first_response_at is None:
                        first_response_at = time.monotonic()
                    content_parts.append(content)
                    if (
                        response_repetition_guard is not None
                        and response_repetition_guard.add(content)
                    ):
                        if verbose:
                            print(
                                "\n[LLM] Repetition guard stopped the response stream.",
                                flush=True,
                            )
                        content_so_far = "".join(content_parts)
                        raise _RepetitionDetected(
                            content_so_far, len(content_so_far.split())
                        )
                    if verbose:
                        if last_stream_output != "response":
                            if last_stream_output is not None:
                                print()
                            print("[LLM] Generated response:", flush=True)
                            last_stream_output = "response"
                        print(content, end="", flush=True)
        finally:
            completed_at = time.monotonic()
            self.last_reasoning_content = "".join(reasoning_parts)
            content = "".join(content_parts)
            self.last_token_count = len(content.split())
            self.last_generation_metrics = self._build_generation_metrics(
                started_at,
                completed_at,
                first_response_at,
                self.last_reasoning_content,
                content,
            )
            if stream is not None:
                close_stream = getattr(stream, "close", None)
                if callable(close_stream):
                    close_stream()

        if verbose:
            if last_stream_output is not None:
                print()
            print(
                f"[LLM] Stream complete ({self.last_token_count} response words, "
                f"{time.monotonic() - started_at:.1f}s).",
                flush=True,
            )
        return content, self.last_token_count

    @staticmethod
    def _combine_generation_metrics(first, second):
        combined = {}
        for duration_key, count_key, rate_key in (
            (
                "reasoning_time_s",
                "reasoning_token_count_estimate",
                "reasoning_tokens_per_second_estimate",
            ),
            (
                "response_generation_time_s",
                "response_token_count_estimate",
                "response_tokens_per_second_estimate",
            ),
        ):
            duration = (first.get(duration_key) or 0.0) + (
                second.get(duration_key) or 0.0
            )
            count = (first.get(count_key) or 0) + (second.get(count_key) or 0)
            combined[duration_key] = round(duration, 6)
            combined[count_key] = count
            combined[rate_key] = round(count / duration, 3) if duration else None
        return combined

    @staticmethod
    def _build_generation_metrics(
        started_at, completed_at, first_response_at, reasoning, response,
        response_token_count=None,
    ):
        reasoning_token_count = len(reasoning.split())
        response_token_count = (
            response_token_count
            if response_token_count is not None
            else len(response.split())
        )
        total_time = max(0.0, completed_at - started_at)
        if reasoning:
            reasoning_time = max(
                0.0,
                (first_response_at or completed_at) - started_at,
            )
            response_time = (
                max(0.0, completed_at - first_response_at)
                if first_response_at is not None
                else 0.0
            )
        else:
            reasoning_time = 0.0
            response_time = total_time

        def tokens_per_second(token_count, duration):
            return round(token_count / duration, 3) if duration > 0 else None

        return {
            "reasoning_time_s": round(reasoning_time, 6),
            "response_generation_time_s": round(response_time, 6),
            "reasoning_token_count_estimate": reasoning_token_count,
            "response_token_count_estimate": response_token_count,
            "reasoning_tokens_per_second_estimate": tokens_per_second(
                reasoning_token_count, reasoning_time
            ),
            "response_tokens_per_second_estimate": tokens_per_second(
                response_token_count, response_time
            ),
        }
    
    def _generate_gemini_content(
        self, prompt, system_prompt, max_tokens, temperature, top_p, verbose=False
    ):
        """Generate content using Gemini models."""
        config = self.genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p
        )
        
        started_at = time.monotonic()
        first_response_at = None
        stream = self.client.models.generate_content_stream(
            model=self.request_model,
            contents=prompt,
            config=config,
        )
        
        content_parts = []
        if verbose:
            print("[LLM] Receiving streamed response:", flush=True)
        
        for chunk in stream:
            content = chunk.text
            if content:
                if first_response_at is None:
                    first_response_at = time.monotonic()
                content_parts.append(content)
                if verbose:
                    print(content, end="", flush=True)
        
        full_content = ''.join(content_parts)
        generation_completed_at = time.monotonic()
        if verbose:
            print()
        
        # Get accurate token count for Gemini
        token_info = self.client.models.count_tokens(
            model=self.request_model, 
            contents=full_content
        )
        token_count = token_info.total_tokens
        self.last_token_count = token_count
        self.last_generation_metrics = self._build_generation_metrics(
            started_at,
            generation_completed_at,
            first_response_at,
            "",
            full_content,
            response_token_count=token_count,
        )
        
        return full_content, token_count