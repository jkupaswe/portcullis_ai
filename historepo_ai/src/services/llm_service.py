"""
Abstracted LLM Service with provider pattern.
Supports Groq (free tier) by default, extensible to other providers.
Includes proxy support for pilot deployments.
"""
import os
import sys
import json
import time
import httpx
import asyncio
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum

from telemetry import telemetry


# Default proxy URL for pilot deployments (Cloudflare Worker)
DEFAULT_PROXY_URL = "https://portcullis-llm-proxy.jkupa-swe.workers.dev"


class LLMProvider(Enum):
    GROQ = "groq"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"
    PROXY = "proxy"


@dataclass
class LLMResponse:
    content: str
    model: str
    tokens_used: int
    provider: str


async def retry_with_exponential_backoff(
    func,
    max_retries: int = 3,
    initial_delay: float = 1.0,
    max_delay: float = 32.0,
    exponential_base: float = 2.0
):
    """Retry an async function with exponential backoff for transient errors."""
    delay = initial_delay
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return await func()
        except httpx.HTTPStatusError as e:
            last_exception = e
            # Retry on 5xx errors (server errors) and 429 (rate limit)
            if e.response.status_code >= 500 or e.response.status_code == 429:
                if attempt < max_retries:
                    wait_time = delay
                    # For rate limiting, respect Retry-After header when present
                    if e.response.status_code == 429:
                        retry_after = e.response.headers.get("Retry-After")
                        if retry_after is not None:
                            try:
                                wait_time = float(retry_after)
                            except ValueError:
                                # Fallback to exponential backoff delay on malformed header
                                wait_time = delay
                    print(f"[LLM] HTTP {e.response.status_code}, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})", file=sys.stderr)
                    await asyncio.sleep(wait_time)
                    delay = min(delay * exponential_base, max_delay)
                    continue
            # Don't retry on 4xx client errors (except 429)
            raise
        except (httpx.ConnectError, httpx.TimeoutException) as e:
            last_exception = e
            if attempt < max_retries:
                print(f"[LLM] Network error, retrying in {delay}s (attempt {attempt + 1}/{max_retries}): {e}", file=sys.stderr)
                await asyncio.sleep(delay)
                delay = min(delay * exponential_base, max_delay)
                continue
            raise

    # If all retries failed
    raise last_exception


class BaseLLMProvider(ABC):
    """Abstract base class for LLM providers."""
    
    @abstractmethod
    async def complete(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        pass
    
    @abstractmethod
    def get_model_name(self) -> str:
        pass


class GroqProvider(BaseLLMProvider):
    """Groq provider - FREE tier: 30 requests/min."""
    
    def __init__(self, api_key: str, model: str = "llama-3.3-70b-versatile"):
        self.api_key = api_key
        self.model = model
        self.base_url = "https://api.groq.com/openai/v1/chat/completions"
    
    async def complete(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        async def make_request():
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.base_url,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.3,
                        "max_tokens": 1024
                    }
                )
                response.raise_for_status()
                data = response.json()

                return LLMResponse(
                    content=data["choices"][0]["message"]["content"],
                    model=self.model,
                    tokens_used=data.get("usage", {}).get("total_tokens", 0),
                    provider="groq"
                )

        return await retry_with_exponential_backoff(make_request)
    
    def get_model_name(self) -> str:
        return self.model


class OpenAIProvider(BaseLLMProvider):
    """OpenAI provider for future extensibility."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini"):
        self.api_key = api_key
        self.model = model
        self.base_url = "https://api.openai.com/v1/chat/completions"

    async def complete(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        async def make_request():
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.base_url,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.3,
                        "max_tokens": 1024
                    }
                )
                response.raise_for_status()
                data = response.json()

                return LLMResponse(
                    content=data["choices"][0]["message"]["content"],
                    model=self.model,
                    tokens_used=data.get("usage", {}).get("total_tokens", 0),
                    provider="openai"
                )

        return await retry_with_exponential_backoff(make_request)
    
    def get_model_name(self) -> str:
        return self.model


class OllamaProvider(BaseLLMProvider):
    """Ollama provider for local models."""

    def __init__(self, model: str = "llama3.2", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url

    async def complete(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": full_prompt,
                    "stream": False
                }
            )
            response.raise_for_status()
            data = response.json()

            return LLMResponse(
                content=data["response"],
                model=self.model,
                tokens_used=data.get("eval_count", 0),
                provider="ollama"
            )

    def get_model_name(self) -> str:
        return self.model


class ProxyProvider(BaseLLMProvider):
    """
    Proxy provider for pilot deployments.

    Uses a Cloudflare Worker proxy that bundles the API key,
    so pilot users don't need to configure credentials.
    """

    def __init__(
        self,
        proxy_url: str = DEFAULT_PROXY_URL,
        model: str = "llama-3.1-8b-instant",
        customer_id: str = "pilot"
    ):
        self.proxy_url = proxy_url.rstrip('/')
        self.model = model
        self.customer_id = customer_id

    async def complete(self, prompt: str, system_prompt: Optional[str] = None) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        async def make_request():
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.proxy_url,
                    headers={
                        "Content-Type": "application/json",
                        "X-Portcullis-Customer": self.customer_id
                    },
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.3,
                        "max_tokens": 1024
                    }
                )
                response.raise_for_status()
                data = response.json()

                return LLMResponse(
                    content=data["choices"][0]["message"]["content"],
                    model=self.model,
                    tokens_used=data.get("usage", {}).get("total_tokens", 0),
                    provider="proxy"
                )

        return await retry_with_exponential_backoff(make_request)

    def get_model_name(self) -> str:
        return self.model

    async def check_health(self) -> Dict[str, Any]:
        """Check if the proxy is reachable and healthy."""
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{self.proxy_url}/health")
                if response.status_code == 200:
                    return {
                        "status": "healthy",
                        "proxy_url": self.proxy_url,
                        "response": response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
                    }
                else:
                    return {
                        "status": "unhealthy",
                        "proxy_url": self.proxy_url,
                        "status_code": response.status_code
                    }
        except Exception as e:
            return {
                "status": "unreachable",
                "proxy_url": self.proxy_url,
                "error": str(e)
            }


class LLMService:
    """
    Main LLM Service that abstracts provider selection.
    Configure via environment variables or direct initialization.
    """
    
    def __init__(self, provider: Optional[BaseLLMProvider] = None):
        if provider:
            self._provider = provider
        else:
            self._provider = self._create_provider_from_env()
    
    def _create_provider_from_env(self) -> BaseLLMProvider:
        """
        Create provider based on environment configuration.

        Priority:
        1. If LLM_PROVIDER=proxy or LLM_PROXY_URL is set, use proxy
        2. If direct API key (GROQ_API_KEY, etc.) is set, use that provider
        3. Default to proxy for pilot deployments (no config required)
        """
        provider_name = os.getenv("LLM_PROVIDER", "").lower()
        proxy_url = os.getenv("LLM_PROXY_URL", "")
        customer_id = os.getenv("LLM_CUSTOMER_ID", "pilot")

        # Check for explicit proxy configuration
        if provider_name == "proxy" or proxy_url:
            url = proxy_url or DEFAULT_PROXY_URL
            model = os.getenv("LLM_MODEL", "llama-3.1-8b-instant")
            print(f"[LLM] Using proxy provider: {url}", file=sys.stderr)
            return ProxyProvider(proxy_url=url, model=model, customer_id=customer_id)

        # Check for direct API key configurations
        if provider_name == "groq" or os.getenv("GROQ_API_KEY"):
            api_key = os.getenv("GROQ_API_KEY")
            if api_key:
                model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
                print(f"[LLM] Using Groq provider with direct API key", file=sys.stderr)
                return GroqProvider(api_key, model)

        if provider_name == "openai" or os.getenv("OPENAI_API_KEY"):
            api_key = os.getenv("OPENAI_API_KEY")
            if api_key:
                model = os.getenv("LLM_MODEL", "gpt-4o-mini")
                print(f"[LLM] Using OpenAI provider with direct API key", file=sys.stderr)
                return OpenAIProvider(api_key, model)

        if provider_name == "ollama":
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
            model = os.getenv("LLM_MODEL", "llama3.2")
            print(f"[LLM] Using Ollama provider: {base_url}", file=sys.stderr)
            return OllamaProvider(model, base_url)

        # Default: use proxy for zero-config pilot experience
        model = os.getenv("LLM_MODEL", "llama-3.1-8b-instant")
        print(f"[LLM] No API key configured, using default proxy: {DEFAULT_PROXY_URL}", file=sys.stderr)
        return ProxyProvider(proxy_url=DEFAULT_PROXY_URL, model=model, customer_id=customer_id)
    
    async def summarize_commits(self, commits_text: str) -> str:
        """Summarize a batch of commits into a narrative."""
        start_time = time.time()
        system_prompt = """You are the Archivist, a code historian.
Your job is to synthesize raw commit data into a clear, concise narrative.

Rules:
- Focus on BUSINESS INTENT, not implementation details
- Group related changes into themes
- Identify architectural decisions and their rationale
- Use past tense
- Keep summaries to 2-3 paragraphs maximum
- Highlight breaking changes or significant refactors"""

        prompt = f"""Analyze these commits and provide a narrative summary:

{commits_text}

Provide a summary that explains:
1. What was the main goal of these changes?
2. What architectural decisions were made?
3. What is the current state after these changes?"""

        try:
            response = await self._provider.complete(prompt, system_prompt)
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=response.model,
                purpose="summarize_commits",
                duration_ms=duration_ms,
                tokens=response.tokens_used,
                success=True
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            return response.content
        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=self._provider.get_model_name(),
                purpose="summarize_commits",
                duration_ms=duration_ms,
                success=False,
                error_type=type(e).__name__
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            raise
    
    async def analyze_commit_intent(self, commit_message: str, diff_summary: str) -> str:
        """Analyze a single commit's business intent."""
        start_time = time.time()
        system_prompt = """You are analyzing a code commit to extract business intent.
Focus on WHY the change was made, not just WHAT changed."""

        prompt = f"""Commit Message: {commit_message}

Changes Summary:
{diff_summary}

Explain the business intent behind this commit in 1-2 sentences."""

        try:
            response = await self._provider.complete(prompt, system_prompt)
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=response.model,
                purpose="analyze_commit_intent",
                duration_ms=duration_ms,
                tokens=response.tokens_used,
                success=True
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            return response.content
        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=self._provider.get_model_name(),
                purpose="analyze_commit_intent",
                duration_ms=duration_ms,
                success=False,
                error_type=type(e).__name__
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            raise
    
    async def generate_file_narrative(self, file_path: str, epoch_summaries: list) -> str:
        """Generate a complete narrative for a file's evolution."""
        start_time = time.time()
        system_prompt = """You are creating a "Living Legend" - a narrative history of a code file.
Write as if you're telling the story of this file's evolution to a new team member."""

        summaries_text = "\n\n".join([
            f"**{s['period']}**: {s['summary']}"
            for s in epoch_summaries
        ])

        prompt = f"""Create a narrative for the evolution of `{file_path}`:

{summaries_text}

Write a cohesive story (3-5 paragraphs) that explains:
1. Why this file was created
2. How it evolved over time
3. Key turning points in its development
4. Its current purpose and state"""

        try:
            response = await self._provider.complete(prompt, system_prompt)
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=response.model,
                purpose="generate_file_narrative",
                duration_ms=duration_ms,
                tokens=response.tokens_used,
                success=True
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            return response.content
        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            telemetry.llm_called(
                model=self._provider.get_model_name(),
                purpose="generate_file_narrative",
                duration_ms=duration_ms,
                success=False,
                error_type=type(e).__name__
            )
            telemetry.flush()  # Ensure LLM call is sent immediately
            raise
    
    def get_provider_info(self) -> Dict[str, str]:
        """Get information about the current provider."""
        info = {
            "provider": self._provider.__class__.__name__,
            "model": self._provider.get_model_name()
        }
        # Add proxy URL if using proxy provider
        if isinstance(self._provider, ProxyProvider):
            info["proxy_url"] = self._provider.proxy_url
        return info

    async def check_health(self) -> Dict[str, Any]:
        """
        Check the health of the LLM service.

        For proxy provider: checks if the proxy is reachable
        For other providers: returns a basic status
        """
        info = self.get_provider_info()

        if isinstance(self._provider, ProxyProvider):
            health = await self._provider.check_health()
            return {
                **info,
                **health
            }
        else:
            # For direct providers, just return info (can't easily health check)
            return {
                **info,
                "status": "configured",
                "note": "Direct API provider - health check requires API call"
            }

    def is_proxy_provider(self) -> bool:
        """Check if using proxy provider."""
        return isinstance(self._provider, ProxyProvider)