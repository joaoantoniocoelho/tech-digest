"""The one door to Workers AI: send instructions and data, get a JSON object back."""

import json
import os
import re

import httpx

MODEL = "@cf/openai/gpt-oss-120b"


def ask_json(
    instructions: str,
    data: str,
    max_output_tokens: int,
    effort: str = "low",
    temperature: float = 0.2,
) -> dict:
    account = os.getenv("CF_ACCOUNT_ID", "").strip()
    token = os.getenv("CF_WORKERS_AI_TOKEN", "").strip()

    if not re.fullmatch("[a-fA-F0-9]{32}", account) or not token:
        raise ValueError("configure CF_ACCOUNT_ID and CF_WORKERS_AI_TOKEN")

    response = httpx.post(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/responses",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "model": MODEL,
            "instructions": instructions,
            "input": data,
            "max_output_tokens": max_output_tokens,
            "reasoning": {"effort": effort},
            "temperature": temperature,
            "stream": False,
        },
        # Thousands of output tokens can take more than a minute.
        timeout=httpx.Timeout(150, connect=5),
    )
    response.raise_for_status()
    body = response.json()

    if body.get("status") not in (None, "completed"):
        raise ValueError("incomplete response")

    text = "".join(
        part["text"]
        for message in body["output"]
        if message.get("type") == "message"
        for part in message["content"]
        if part.get("type") == "output_text"
    )
    answer = json.loads(text.strip().removeprefix("```json").removesuffix("```"))

    if not isinstance(answer, dict):
        raise ValueError("expected a JSON object")

    return answer
