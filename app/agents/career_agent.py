"""Career agent: roadmap, certifications, learning plan. Uses RAG for grounding + user memory."""
from app.rag import question_bank
from app.services import memory_store, openai_service

SYSTEM = """You are a senior career coach for technology professionals.
Use the REFERENCE MATERIAL when relevant and do not invent certification details.
Personalise using the USER PROFILE if present. Return ONLY JSON:
{
  "roadmap": "<short narrative roadmap, 3-6 sentences>",
  "skills": ["key skills to build, most important first"],
  "certifications": ["certifications in a sensible order"],
  "learning_plan": ["ordered milestones, e.g. 'Months 1-2: ...'"]
}"""


def advise(question: str, user_id: str | None = None, role: str = "", experience: str = "", goal: str = "") -> dict:
    context = question_bank.retrieve(f"{question} {role} {goal}", k=5)
    user = (
        f"{memory_store.profile_prompt(user_id)}\n\n"
        f"QUESTION: {question}\nCurrent role: {role}\nExperience: {experience}\nGoal: {goal}\n\n"
        f"REFERENCE MATERIAL:\n{chr(10).join(context) if context else '(none)'}"
    )
    data = openai_service.chat_json(SYSTEM, user, temperature=0.4)
    for key in ("skills", "certifications", "learning_plan"):
        data.setdefault(key, [])
    data.setdefault("roadmap", "")
    return data
