from app.services import openai_service

SYSTEM = """You are an expert technical recruiter and ATS analyst.
Compare the resume to the job description and return ONLY a JSON object:
{
  "match_score": <integer 0-100, how well the resume fits the job>,
  "summary": "<2-3 sentence overall assessment>",
  "resume_skills": ["skills actually evidenced in the resume"],
  "required_skills": ["skills the job description asks for"],
  "matched_skills": ["required skills the resume shows"],
  "missing_skills": ["required skills the resume does NOT show"],
  "strengths": ["short bullets"],
  "improvements": ["specific, actionable resume edits for this job"]
}
Be honest and strict. Only list a skill as matched if the resume gives evidence for it."""


def review(resume_text: str, job_description: str) -> dict:
    user = f"RESUME:\n{resume_text[:12000]}\n\nJOB DESCRIPTION:\n{job_description[:8000]}"
    result = openai_service.chat_json(SYSTEM, user)
    result["match_score"] = max(0, min(100, int(result.get("match_score", 0))))
    for key in ("resume_skills", "required_skills", "matched_skills",
                "missing_skills", "strengths", "improvements"):
        result.setdefault(key, [])
    result.setdefault("summary", "")
    return result
