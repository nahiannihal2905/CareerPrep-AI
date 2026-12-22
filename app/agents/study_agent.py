from app.services import openai_service

SYSTEM = """You are a learning coach. Turn the candidate's missing skills into a weekly study plan
that gets them ready for the target role. Return ONLY JSON:
{
  "total_weeks": <int>,
  "weeks": [
    {
      "week": 1,
      "focus": "<theme>",
      "skills": ["skills covered"],
      "tasks": ["concrete tasks, e.g. build X, read Y, practice Z"],
      "resources": ["specific free or well-known resources / certifications"],
      "hours": <int estimated hours>
    }
  ]
}
Prioritise the most important missing skills first. Keep it between 2 and 12 weeks.
Assume {hours} study hours per week."""


def build_plan(review: dict, job_description: str, hours_per_week: int = 8) -> dict:
    missing = review.get("missing_skills", [])
    if not missing:
        return {"total_weeks": 0, "weeks": [], "note": "No major skill gaps found. Focus on interview practice."}
    user = (
        f"JOB DESCRIPTION:\n{job_description[:5000]}\n\n"
        f"MISSING SKILLS: {', '.join(missing)}\n"
        f"EXISTING SKILLS: {', '.join(review.get('resume_skills', []))}"
    )
    plan = openai_service.chat_json(SYSTEM.replace("{hours}", str(hours_per_week)), user, temperature=0.4)
    plan.setdefault("weeks", [])
    plan.setdefault("total_weeks", len(plan["weeks"]))
    return plan
