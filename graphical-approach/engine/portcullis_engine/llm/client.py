"""Thin wrapper for Anthropic API calls.

Used ONLY for ontology generation and report synthesis.
Never used in the analysis pipeline itself.
"""

from __future__ import annotations

import os

from anthropic import Anthropic

_DEFAULT_TIMEOUT = 120  # seconds


def get_client() -> Anthropic:
    """Get Anthropic client. Raises if ANTHROPIC_API_KEY not set."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY environment variable is required. "
            "Set it with: export ANTHROPIC_API_KEY='sk-ant-...'"
        )
    return Anthropic(api_key=api_key, timeout=_DEFAULT_TIMEOUT)


def call_claude(prompt: str, system: str = "", max_tokens: int = 8192) -> str:
    """Send a prompt to Claude and return the text response.

    Raises:
        RuntimeError: If the response was truncated due to max_tokens.
        IndexError: If the response contains no content blocks.
    """
    client = get_client()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=max_tokens,
        temperature=0.3,
        system=system if system else "",
        messages=[{"role": "user", "content": prompt}],
    )

    if not message.content:
        raise RuntimeError("LLM returned an empty response (no content blocks).")

    if message.stop_reason == "max_tokens":
        raise RuntimeError(
            f"LLM response was truncated (hit max_tokens={max_tokens}). "
            "The output is incomplete. Consider increasing max_tokens."
        )

    return message.content[0].text
