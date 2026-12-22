"""Central configuration.

Secrets come from Azure Key Vault when KEY_VAULT_URL is set (using Managed Identity in
Azure, or `az login` on your machine). Otherwise they come from environment variables / .env.
"""
import os
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()

# Environment variable name -> Key Vault secret name (Key Vault names can't contain "_")
SECRET_NAMES = {
    "AZURE_OPENAI_KEY": "openai-key",
    "COSMOS_KEY": "cosmos-key",
    "COSMOS_CONNECTION_STRING": "cosmos-connection-string",
    "API_KEY": "careerprep-api-key",
}


@lru_cache(maxsize=1)
def _vault_client():
    url = os.getenv("KEY_VAULT_URL")
    if not url:
        return None
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.secrets import SecretClient

    return SecretClient(vault_url=url, credential=DefaultAzureCredential())


def get_secret(env_name: str, default: str | None = None) -> str | None:
    """Key Vault first (if configured), then environment variable, then default."""
    vault = _vault_client()
    if vault is not None and env_name in SECRET_NAMES:
        try:
            return vault.get_secret(SECRET_NAMES[env_name]).value
        except Exception:
            pass  # fall through to env var
    return os.getenv(env_name, default)


def get(name: str, default: str | None = None) -> str | None:
    return os.getenv(name, default)
