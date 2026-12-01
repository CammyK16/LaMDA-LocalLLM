"""
Core LLM Interface classes for different model providers.
Handles the low-level interaction with OpenAI and Google Gemini APIs.
"""

import os


class LLMClient:
    """Unified interface for different LLM providers."""
    
    def __init__(self, model_name=None):
        self.model_name = model_name or os.getenv("LLM_MODEL", "gpt-4o")
        self.request_model = self.model_name
        self.client = None
        self.provider = None
        self.last_reasoning_content = ""
        self.last_token_count = 0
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
    
    def generate_content(self, prompt, system_prompt, max_tokens=1024, temperature=0.7, top_p=1.0):
        """Generate content using the appropriate model."""
        if self.provider in {"openai", "openrouter", "ollama"}:
            return self._generate_openai_content(prompt, system_prompt, max_tokens, temperature, top_p)
        elif self.provider == "gemini":
            return self._generate_gemini_content(prompt, system_prompt, max_tokens, temperature, top_p)
    
    def _generate_openai_content(self, prompt, system_prompt, max_tokens, temperature, top_p):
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
            think = os.getenv("OLLAMA_THINK", "true").strip().strip('"').strip("'").lower() in {"1", "true", "yes", "on"}
            request["reasoning_effort"] = "medium" if think else "none"

        stream = self.client.chat.completions.create(**request)
        
        content_parts = []
        reasoning_parts = []
        token_count = 0
        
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
            token_count += len(content.split())
            content_parts.append(content)
            reasoning_parts.append(reasoning)

        self.last_reasoning_content = ''.join(reasoning_parts)
        self.last_token_count = token_count
        return ''.join(content_parts), token_count
    
    def _generate_gemini_content(self, prompt, system_prompt, max_tokens, temperature, top_p):
        """Generate content using Gemini models."""
        config = self.genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p
        )
        
        stream = self.client.models.generate_content_stream(
            model=self.request_model,
            contents=prompt,
            config=config,
        )
        
        content_parts = []
        
        for chunk in stream:
            content = chunk.text
            if content:
                content_parts.append(content)
        
        full_content = ''.join(content_parts)
        
        # Get accurate token count for Gemini
        token_info = self.client.models.count_tokens(
            model=self.request_model, 
            contents=full_content
        )
        token_count = token_info.total_tokens
        
        return full_content, token_count