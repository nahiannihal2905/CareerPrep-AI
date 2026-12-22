import json

from openai import AzureOpenAI

from app import config

CHAT_DEPLOYMENT = config.get("CHAT_DEPLOYMENT", "gpt-4.1-mini")
EMBED_DEPLOYMENT = config.get("EMBED_DEPLOYMENT", "text-embedding-3-small")

_client = None


def client() -> AzureOpenAI:
    global _client
    if _client is None:
        key = config.get_secret("AZURE_OPENAI_KEY")
        endpoint = config.get("AZURE_OPENAI_ENDPOINT")
        if not endpoint:
            raise RuntimeError("AZURE_OPENAI_ENDPOINT is not set")
        api_version = config.get("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
        if key:
            _client = AzureOpenAI(azure_endpoint=endpoint, api_key=key, api_version=api_version)
        else:  # Managed Identity in Azure
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            provider = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
            )
            _client = AzureOpenAI(
                azure_endpoint=endpoint, azure_ad_token_provider=provider, api_version=api_version
            )
    return _client


def chat(messages: list[dict], temperature: float = 0.3) -> str:
    resp = client().chat.completions.create(
        model=CHAT_DEPLOYMENT, messages=messages, temperature=temperature
    )
    return resp.choices[0].message.content or ""


def chat_json(system: str, user: str, temperature: float = 0.2) -> dict:
    """Ask the model for a JSON object and parse it."""
    resp = client().chat.completions.create(
        model=CHAT_DEPLOYMENT,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
        response_format={"type": "json_object"},
    )
    return json.loads(resp.choices[0].message.content or "{}")


def embed(texts: list[str]) -> list[list[float]]:
    resp = client().embeddings.create(model=EMBED_DEPLOYMENT, input=texts)
    return [d.embedding for d in resp.data]
