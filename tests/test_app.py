"""Offline tests: the Azure OpenAI calls are replaced with a fake model."""
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.rag import question_bank
from app.services import memory_store, openai_service


def fake_chat_json(system, user, temperature=0.2):
    s = system.lower()
    if "route messages" in s:
        u = user.lower()
        for key, intent in [("resume", "resume"), ("interview", "interview"), ("roadmap", "career"),
                            ("missing", "skill_gap"), ("study", "study_plan")]:
            if key in u:
                return {"intent": intent}
        return {"intent": "general"}
    if "technical recruiter" in s:
        return {"match_score": 72, "summary": "Decent fit.", "resume_skills": ["Python", "Azure"],
                "required_skills": ["Python", "Azure", "Sentinel"], "matched_skills": ["Python", "Azure"],
                "missing_skills": ["Sentinel"], "strengths": ["Cloud"], "improvements": ["Add metrics"]}
    if "experienced interviewer" in s:
        return {"questions": [f"Question {i}?" for i in range(1, 6)]}
    if "interview coach" in s:
        return {"score": 7, "feedback": "Good.", "better_answer_tip": "Use STAR."}
    if "learning coach" in s:
        return {"total_weeks": 2, "weeks": [
            {"week": 1, "focus": "Sentinel", "skills": ["Sentinel"], "tasks": ["Lab"], "resources": ["Docs"], "hours": 8},
            {"week": 2, "focus": "KQL", "skills": ["KQL"], "tasks": ["Queries"], "resources": ["Docs"], "hours": 8}]}
    if "career coach" in s:
        return {"roadmap": "Go step by step.", "skills": ["Zero Trust"], "certifications": ["SC-100"],
                "learning_plan": ["Month 1: AZ-500"]}
    if "skills analyst" in s:
        return {"current_role": "Engineer", "target_role": "Architect", "have": ["Azure"],
                "gaps": [{"skill": "Sentinel", "priority": "high", "why": "Core SOC tool"}], "summary": "One gap."}
    raise AssertionError(f"unexpected prompt: {system[:60]}")


def fake_embed(texts):
    out = []
    for t in texts:
        h = hashlib.sha256(t.encode()).digest()
        out.append([b / 255 for b in h[:8]])
    return out


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setattr(openai_service, "chat_json", fake_chat_json)
    monkeypatch.setattr(openai_service, "chat", lambda messages, temperature=0.3: "Hello! I can help with careers.")
    monkeypatch.setattr(openai_service, "embed", fake_embed)
    monkeypatch.setattr(question_bank, "retrieve", lambda q, k=5: ["Zero trust reference chunk"])
    monkeypatch.setattr(memory_store, "_backend", memory_store._LocalBackend())
    from app.main import app
    return TestClient(app)


H = {"X-API-Key": "test-key"}
RESUME = "Experienced engineer with Python and Azure. " * 5
JD = "We need Python, Azure and Sentinel experience for a security role."


def test_health_and_auth(client):
    assert client.get("/health").json() == {"status": "healthy", "memory": "local"}
    assert client.post("/connector/chat", json={"message": "hi"}).status_code == 401
    assert client.post("/connector/chat", json={"message": "hi"}, headers={"X-API-Key": "bad"}).status_code == 401


def test_connector_requires_configured_key(client, monkeypatch):
    monkeypatch.delenv("API_KEY")
    assert client.post("/connector/chat", json={"message": "hi"}, headers=H).status_code == 503


def test_full_connector_flow(client):
    r = client.post("/connector/resume-review", headers=H,
                    json={"resume_text": RESUME, "job_description": JD, "user_id": "u1"})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert r.json()["review"]["match_score"] == 72
    assert "Python" in memory_store.get_profile("u1")["skills"]  # long-term memory written

    r = client.post("/connector/interview", headers=H, json={"session_id": sid})
    assert r.json()["question"] == "Question 1?"
    for i in range(5):
        r = client.post("/connector/interview", headers=H, json={"session_id": sid, "answer": "my answer"}).json()
        assert r["feedback"]["score"] == 7
    assert r["done"] is True and r["average_score"] == 7.0

    assert len(client.post("/connector/study-plan", headers=H, json={"session_id": sid}).json()["weeks"]) == 2
    assert client.post("/connector/skill-gap", headers=H,
                       json={"question": "gaps for SC-100", "session_id": sid}).json()["gaps"][0]["skill"] == "Sentinel"
    assert client.post("/connector/career-advice", headers=H,
                       json={"goal": "Security Architect", "user_id": "u1"}).json()["certifications"] == ["SC-100"]
    assert memory_store.get_profile("u1")["goals"] == "Security Architect"


def test_langgraph_routing_and_interview_state(client):
    sid = client.post("/api/chat", json={"message": "Build me a roadmap", "user_id": "u2"}).json()
    assert sid["intent"] == "career"

    # no resume yet -> agent asks for it instead of failing
    r = client.post("/api/chat", json={"message": "Review my resume", "session_id": sid["session_id"]}).json()
    assert r["intent"] == "resume" and "resume" in r["reply"].lower()

    r = client.post("/api/chat", json={"message": "Review my resume", "resume_text": RESUME,
                                       "job_description": JD, "user_id": "u2"}).json()
    sid = r["session_id"]
    assert "72/100" in r["reply"]

    r = client.post("/api/chat", json={"message": "mock interview please", "session_id": sid}).json()
    assert r["intent"] == "interview" and "Question 1: Question 1?" in r["reply"]
    # once an interview is running, any message is treated as an answer
    r = client.post("/api/chat", json={"message": "I would use zero trust", "session_id": sid}).json()
    assert r["intent"] == "interview" and "Score: 7/10" in r["reply"] and "Question 2 of 5" in r["reply"]
    # greeting outside an interview goes to the general agent
    assert client.post("/api/chat", json={"message": "hello"}).json()["intent"] == "general"


def test_website_endpoints_still_work(client):
    r = client.post("/api/analyze", data={"job_description": JD},
                    files={"resume": ("r.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 400
    assert client.post("/api/study-plan", json={"session_id": "nope"}).status_code == 404
    assert client.get("/").status_code == 200


def test_rag_ingest_and_retrieve(tmp_path, monkeypatch):
    monkeypatch.setattr(openai_service, "embed", fake_embed)
    monkeypatch.setattr(question_bank, "DB_DIR", tmp_path / "db")
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "guide.md").write_text("zero trust " * 600)
    monkeypatch.setattr(question_bank, "KNOWLEDGE_DIR", kb)
    n = question_bank.ingest()
    assert n >= 2  # chunked: 1200 words / (500-50 step)
    assert question_bank.retrieve("zero trust", k=3)
