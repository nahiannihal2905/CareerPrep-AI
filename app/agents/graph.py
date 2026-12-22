"""LangGraph orchestration.

    START -> supervisor -> (resume | interview | career | skill_gap | general) -> END

The supervisor classifies the user's intent. Each specialised agent has a system prompt,
tool access (RAG retrieval), memory access (Cosmos profile/session) and an output schema.
"""
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents import career_agent, interview_agent, resume_agent, skill_gap_agent, study_agent
from app.services import memory_store, openai_service

INTENTS = ["resume", "interview", "career", "skill_gap", "study_plan", "general"]

SUPERVISOR_SYSTEM = f"""You route messages for a career-prep assistant. Choose exactly one intent:
- resume: review/score/improve a resume, ATS, resume vs job match
- interview: mock interview, practice questions, answering an interview question
- career: career roadmap, certifications, what to learn to reach a role
- skill_gap: what skills am I missing, gap analysis for a role or certification
- study_plan: weekly study plan / schedule to learn missing skills
- general: anything else, greetings, unclear
Return ONLY JSON: {{"intent": "<one of {INTENTS}>"}}"""


class State(TypedDict, total=False):
    message: str
    user_id: str
    session_id: str
    session: dict
    intent: str
    reply: str
    data: dict[str, Any]


# ---------- supervisor ----------
def supervisor(state: State) -> State:
    session = state.get("session") or {}
    # An interview in progress means every message is an answer, unless the user asks to stop.
    qs, answers = session.get("questions"), session.get("answers", [])
    msg = state["message"].strip().lower()
    if qs and len(answers) < len(qs) and not any(w in msg for w in ("stop interview", "end interview", "quit")):
        return {"intent": "interview"}
    try:
        intent = openai_service.chat_json(SUPERVISOR_SYSTEM, state["message"]).get("intent", "general")
    except Exception:
        intent = "general"
    return {"intent": intent if intent in INTENTS else "general"}


def route(state: State) -> str:
    return state["intent"]


def _need_resume(session: dict) -> bool:
    return not (session.get("review") and session.get("job_description"))


NEED_RESUME_MSG = (
    "I need your resume and the job description first. Please upload your resume PDF and "
    "paste the job description on the website, or send them as text, then ask again."
)


# ---------- agents ----------
def resume_node(state: State) -> State:
    session = state.get("session") or {}
    if _need_resume(session):
        if session.get("resume_text") and session.get("job_description"):
            session["review"] = resume_agent.review(session["resume_text"], session["job_description"])
        else:
            return {"reply": NEED_RESUME_MSG, "data": {}}
    r = session["review"]
    if state.get("user_id"):
        memory_store.update_profile(state["user_id"], skills=r.get("resume_skills", []))
    reply = (
        f"Resume match score: {r['match_score']}/100.\n{r['summary']}\n\n"
        f"Missing skills: {', '.join(r['missing_skills']) or 'none'}\n"
        f"Top improvements:\n- " + "\n- ".join(r["improvements"][:5])
    )
    return {"reply": reply, "data": {"review": r}, "session": session}


def interview_node(state: State) -> State:
    session = state.get("session") or {}
    if _need_resume(session):
        return {"reply": NEED_RESUME_MSG, "data": {}}
    questions = session.get("questions")
    answers = session.get("answers", [])
    if questions and len(answers) < len(questions):
        idx = len(answers)
        fb = interview_agent.evaluate_answer(questions[idx], state["message"], session["job_description"])
        answers.append({"question": questions[idx], "answer": state["message"], **fb})
        session["answers"] = answers
        text = f"Score: {fb['score']}/10. {fb['feedback']} Tip: {fb['better_answer_tip']}\n\n"
        if idx + 1 < len(questions):
            text += f"Question {idx + 2} of {len(questions)}: {questions[idx + 1]}"
            return {"reply": text, "data": {"feedback": fb, "done": False}, "session": session}
        avg = round(sum(a["score"] for a in answers) / len(answers), 1)
        text += f"Interview complete. Average score: {avg}/10."
        return {"reply": text, "data": {"feedback": fb, "done": True, "average_score": avg}, "session": session}
    # start a new interview
    questions = interview_agent.generate_questions(session["job_description"], session["review"])
    session["questions"], session["answers"] = questions, []
    return {
        "reply": f"Let's start your mock interview ({len(questions)} questions).\n\nQuestion 1: {questions[0]}",
        "data": {"question": questions[0], "total": len(questions)},
        "session": session,
    }


def career_node(state: State) -> State:
    session = state.get("session") or {}
    jd = session.get("job_description", "")
    out = career_agent.advise(state["message"], state.get("user_id"), goal=jd[:300])
    if state.get("user_id"):
        memory_store.update_profile(state["user_id"], goals=state["message"][:300])
    reply = (
        f"{out['roadmap']}\n\nSkills: {', '.join(out['skills'])}\n"
        f"Certifications: {', '.join(out['certifications'])}\n"
        "Learning plan:\n- " + "\n- ".join(out["learning_plan"])
    )
    return {"reply": reply, "data": out}


def skill_gap_node(state: State) -> State:
    session = state.get("session") or {}
    out = skill_gap_agent.analyze(
        state["message"], state.get("user_id"), session.get("review"), session.get("job_description", "")
    )
    lines = [f"- {g['skill']} ({g.get('priority', '?')}): {g.get('why', '')}" for g in out["gaps"]]
    reply = f"{out['summary']}\n\nGaps:\n" + ("\n".join(lines) or "No major gaps found.")
    return {"reply": reply, "data": out}


def study_plan_node(state: State) -> State:
    session = state.get("session") or {}
    if _need_resume(session):
        return {"reply": NEED_RESUME_MSG, "data": {}}
    plan = study_agent.build_plan(session["review"], session["job_description"])
    if not plan["weeks"]:
        return {"reply": plan.get("note", "No skill gaps found."), "data": plan}
    lines = [f"Week {w['week']}: {w['focus']} ({w.get('hours', '?')} hrs)" for w in plan["weeks"]]
    return {"reply": f"Your {plan['total_weeks']}-week study plan:\n" + "\n".join(lines), "data": plan}


def general_node(state: State) -> State:
    reply = openai_service.chat(
        [
            {"role": "system", "content": "You are CareerPrep AI. Briefly help, and mention you can review "
             "resumes, run mock interviews, find skill gaps, and build roadmaps and study plans."},
            {"role": "user", "content": state["message"]},
        ]
    )
    return {"reply": reply, "data": {}}


def build_graph():
    g = StateGraph(State)
    g.add_node("supervisor", supervisor)
    g.add_node("resume", resume_node)
    g.add_node("interview", interview_node)
    g.add_node("career", career_node)
    g.add_node("skill_gap", skill_gap_node)
    g.add_node("study_plan", study_plan_node)
    g.add_node("general", general_node)

    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route, {i: i for i in INTENTS})
    for node in INTENTS:
        g.add_edge(node, END)
    return g.compile()


_graph = None


def run(message: str, session: dict | None = None, user_id: str | None = None) -> State:
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph.invoke({"message": message, "session": session or {}, "user_id": user_id or ""})
