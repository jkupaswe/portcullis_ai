"""
Abstracted LLM Service with provider pattern.
Supports Groq (free tier) by default, extensible to other providers.
"""
import os
import sys
import json
import httpx
import asyncio
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum


class LLMProvider(Enum):
    GROQ = "groq"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"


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
        """Create provider based on environment configuration."""
        provider_name = os.getenv("LLM_PROVIDER", "groq").lower()
        model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
        
        if provider_name == "groq":
            api_key = os.getenv("GROQ_API_KEY")
            if not api_key:
                raise ValueError("GROQ_API_KEY environment variable required")
            return GroqProvider(api_key, model)
        
        elif provider_name == "openai":
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OPENAI_API_KEY environment variable required")
            return OpenAIProvider(api_key, model)
        
        elif provider_name == "ollama":
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
            return OllamaProvider(model, base_url)
        
        else:
            raise ValueError(f"Unknown LLM provider: {provider_name}")
    
    async def summarize_commits(self, commits_text: str) -> str:
        """Summarize a batch of commits into a narrative."""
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
        
        response = await self._provider.complete(prompt, system_prompt)
        return response.content
    
    async def analyze_commit_intent(self, commit_message: str, diff_summary: str) -> str:
        """Analyze a single commit's business intent."""
        system_prompt = """You are analyzing a code commit to extract business intent.
Focus on WHY the change was made, not just WHAT changed."""
        
        prompt = f"""Commit Message: {commit_message}

Changes Summary:
{diff_summary}

Explain the business intent behind this commit in 1-2 sentences."""
        
        response = await self._provider.complete(prompt, system_prompt)
        return response.content
    
    async def generate_file_narrative(self, file_path: str, epoch_summaries: list) -> str:
        """Generate a complete narrative for a file's evolution."""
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
        
        response = await self._provider.complete(prompt, system_prompt)
        return response.content
    
    def get_provider_info(self) -> Dict[str, str]:
        """Get information about the current provider."""
        return {
            "provider": self._provider.__class__.__name__,
            "model": self._provider.get_model_name()
        }