"""Memory layer.

Two kinds of data:
  - sessions: the current resume/JD/review/interview state (short-lived)
  - profiles: long-term user profile (role, skills, certs, goals) used to personalise prompts

Backed by Azure Cosmos DB (database `careerprep`, containers `sessions` and `user_profiles`)
when COSMOS_ENDPOINT is set. Falls back to in-memory dicts for local development.
"""
import time
import uuid

from app import config

DB_NAME = "careerprep"


class _LocalBackend:
    def __init__(self):
        self.data = {"sessions": {}, "user_profiles": {}}

    def get(self, container: str, id_: str):
        return self.data[container].get(id_)

    def put(self, container: str, doc: dict):
        self.data[container][doc["id"]] = doc


class _CosmosBackend:
    def __init__(self, endpoint: str, key: str):
        from azure.cosmos import CosmosClient, PartitionKey

        if key:
            # Account key has full rights, so create the database/containers if they are missing.
            client = CosmosClient(endpoint, credential=key)
            db = client.create_database_if_not_exists(DB_NAME)
            self.containers = {
                "sessions": db.create_container_if_not_exists(
                    id="sessions", partition_key=PartitionKey(path="/id"), default_ttl=60 * 60 * 24 * 7
                ),
                "user_profiles": db.create_container_if_not_exists(
                    id="user_profiles", partition_key=PartitionKey(path="/id")
                ),
            }
        else:
            # Managed Identity only has data-plane rights: infrastructure/deploy.sh creates the
            # database and containers, so just connect to them.
            from azure.identity import DefaultAzureCredential

            client = CosmosClient(endpoint, credential=DefaultAzureCredential())
            db = client.get_database_client(DB_NAME)
            self.containers = {
                "sessions": db.get_container_client("sessions"),
                "user_profiles": db.get_container_client("user_profiles"),
            }

    def get(self, container: str, id_: str):
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        try:
            return self.containers[container].read_item(item=id_, partition_key=id_)
        except CosmosResourceNotFoundError:
            return None

    def put(self, container: str, doc: dict):
        self.containers[container].upsert_item(doc)


def _make_backend():
    endpoint = config.get("COSMOS_ENDPOINT")
    if endpoint:
        try:
            return _CosmosBackend(endpoint, config.get_secret("COSMOS_KEY") or "")
        except Exception as e:  # don't take the whole app down if Cosmos is misconfigured
            print(f"[memory] Cosmos DB unavailable ({e}); using in-memory store")
    return _LocalBackend()


_backend = None


def backend():
    global _backend
    if _backend is None:
        _backend = _make_backend()
    return _backend


def using_cosmos() -> bool:
    return isinstance(backend(), _CosmosBackend)


# ---------- sessions ----------
def create_session(data: dict) -> str:
    sid = uuid.uuid4().hex
    backend().put("sessions", {"id": sid, "created": time.time(), **data})
    return sid


def get_session(sid: str) -> dict | None:
    return backend().get("sessions", sid)


def save_session(sid: str, data: dict) -> None:
    data = {k: v for k, v in data.items() if not k.startswith("_")}
    data["id"] = sid
    backend().put("sessions", data)


# ---------- user profiles ----------
def get_profile(user_id: str) -> dict:
    doc = backend().get("user_profiles", user_id)
    return doc or {"id": user_id, "role": "", "skills": [], "certs": [], "goals": ""}


def update_profile(user_id: str, **fields) -> dict:
    profile = get_profile(user_id)
    for key, value in fields.items():
        if value in (None, "", []):
            continue
        if isinstance(profile.get(key), list) and isinstance(value, list):
            profile[key] = sorted(set(profile[key]) | set(value))
        else:
            profile[key] = value
    profile["updated"] = time.time()
    backend().put("user_profiles", profile)
    return profile


def profile_prompt(user_id: str | None) -> str:
    """Text injected into prompts so the agents remember the user."""
    if not user_id:
        return ""
    p = get_profile(user_id)
    parts = []
    if p.get("role"):
        parts.append(f"Target/current role: {p['role']}")
    if p.get("skills"):
        parts.append(f"Known skills: {', '.join(p['skills'][:30])}")
    if p.get("certs"):
        parts.append(f"Certifications: {', '.join(p['certs'])}")
    if p.get("goals"):
        parts.append(f"Goals: {p['goals']}")
    return ("USER PROFILE (remembered from earlier):\n" + "\n".join(parts)) if parts else ""
