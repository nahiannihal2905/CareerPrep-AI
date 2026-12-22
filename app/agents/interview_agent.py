from app.rag import question_bank
from app.services import openai_service

NUM_QUESTIONS = 5

QUESTION_SYSTEM = """You are an experienced interviewer. Write exactly {n} interview questions
for this role, mixing technical and behavioural. Start easier, get harder.
Use the REFERENCE MATERIAL when it is relevant; otherwise rely on the job description.
Tailor questions to gaps and strengths in the candidate's resume summary.
Return ONLY JSON: {{"questions": ["...", "..."]}}"""

FEEDBACK_SYSTEM = """You are a supportive but honest interview coach.
Evaluate the candidate's answer to the question. Return ONLY JSON:
{
  "score": <integer 1-10>,
  "feedback": "<2-4 sentences: what was good, what was missing>",
  "better_answer_tip": "<one concrete way to improve this answer>"
}"""


def generate_questions(job_description: str, review: dict) -> list[str]:
    context = question_bank.retrieve(job_description[:2000], k=5)
    reference = "\n---\n".join(context) if context else "(none available)"
    user = (
        f"JOB DESCRIPTION:\n{job_description[:6000]}\n\n"
        f"CANDIDATE SUMMARY: {review.get('summary', '')}\n"
        f"Missing skills: {', '.join(review.get('missing_skills', []))}\n\n"
        f"REFERENCE MATERIAL:\n{reference}"
    )
    data = openai_service.chat_json(QUESTION_SYSTEM.format(n=NUM_QUESTIONS), user, temperature=0.6)
    questions = [q for q in data.get("questions", []) if isinstance(q, str)]
    return questions[:NUM_QUESTIONS] or ["Tell me about yourself and why you want this role."]


def evaluate_answer(question: str, answer: str, job_description: str) -> dict:
    user = f"ROLE CONTEXT:\n{job_description[:3000]}\n\nQUESTION: {question}\n\nANSWER: {answer}"
    data = openai_service.chat_json(FEEDBACK_SYSTEM, user)
    data["score"] = max(1, min(10, int(data.get("score", 5))))
    data.setdefault("feedback", "")
    data.setdefault("better_answer_tip", "")
    return data
