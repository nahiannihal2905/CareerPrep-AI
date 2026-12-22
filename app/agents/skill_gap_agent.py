"""Skill gap agent: current role vs target role."""
from app.rag import question_bank
from app.services import memory_store, openai_service

SYSTEM = """You are a skills analyst. Compare the person's current skills with what the target role/cert needs.
Return ONLY JSON:
{
  "current_role": "...",
  "target_role": "...",
  "have": ["relevant skills they already have"],
  "gaps": [{"skill": "...", "priority": "high|medium|low", "why": "..."}],
  "summary": "<2-3 sentences>"
}"""


def analyze(question: str, user_id: str | None, review: dict | None, job_description: str = "") -> dict:
    context = question_bank.retrieve(question or job_description[:500], k=4)
    known = ""
    if review:
        known = (
            f"Skills from resume: {', '.join(review.get('resume_skills', []))}\n"
            f"Missing vs job: {', '.join(review.get('missing_skills', []))}\n"
        )
    user = (
        f"{memory_store.profile_prompt(user_id)}\n\n{known}\n"
        f"QUESTION: {question}\n"
        f"JOB DESCRIPTION:\n{job_description[:4000] or '(none)'}\n\n"
        f"REFERENCE MATERIAL:\n{chr(10).join(context) if context else '(none)'}"
    )
    data = openai_service.chat_json(SYSTEM, user)
    data.setdefault("gaps", [])
    data.setdefault("have", [])
    data.setdefault("summary", "")
    data.setdefault("current_role", "")
    data.setdefault("target_role", "")
    return data
