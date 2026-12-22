import hmac
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import config
from app.agents import career_agent, interview_agent, resume_agent, skill_gap_agent, study_agent
from app.agents import graph as agent_graph
from app.services import memory_store, pdf_service, session_store

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="CareerPrep AI", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "healthy", "memory": "cosmos" if memory_store.using_cosmos() else "local"}


# ---------------------------------------------------------------- helpers
def _session(sid: str) -> dict:
    s = session_store.get(sid)
    if not s:
        raise HTTPException(404, "Session not found. Please analyze your resume again.")
    return s


def _ai(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"AI service error: {e}")


def _analyze_text(resume_text: str, job_description: str, user_id: str | None) -> dict:
    review = _ai(resume_agent.review, resume_text, job_description)
    sid = session_store.create(
        {"resume_text": resume_text, "job_description": job_description, "review": review, "user_id": user_id or ""}
    )
    if user_id:
        memory_store.update_profile(user_id, skills=review.get("resume_skills", []))
    return {"session_id": sid, "review": review}


def _start_interview(sid: str) -> dict:
    s = _session(sid)
    questions = _ai(interview_agent.generate_questions, s["job_description"], s["review"])
    s["questions"], s["answers"] = questions, []
    session_store.save(sid, s)
    return {"total": len(questions), "index": 0, "question": questions[0]}


def _answer_interview(sid: str, answer: str) -> dict:
    s = _session(sid)
    questions = s.get("questions")
    if not questions:
        raise HTTPException(400, "Interview has not been started.")
    idx = len(s["answers"])
    if idx >= len(questions):
        raise HTTPException(400, "Interview already finished.")
    if not answer.strip():
        raise HTTPException(400, "Please type an answer.")
    fb = _ai(interview_agent.evaluate_answer, questions[idx], answer, s["job_description"])
    s["answers"].append({"question": questions[idx], "answer": answer, **fb})
    session_store.save(sid, s)

    done = len(s["answers"]) >= len(questions)
    out = {"feedback": fb, "done": done}
    if done:
        scores = [a["score"] for a in s["answers"]]
        out["average_score"] = round(sum(scores) / len(scores), 1)
    else:
        out.update(index=idx + 1, total=len(questions), question=questions[idx + 1])
    return out


def _study_plan(sid: str) -> dict:
    s = _session(sid)
    return _ai(study_agent.build_plan, s["review"], s["job_description"])


class CareerReq(BaseModel):
    role: str = ""
    experience: str = ""
    goal: str = ""
    question: str = ""
    user_id: str | None = None


def _career(req: CareerReq) -> dict:
    question = req.question or f"Build me a roadmap to reach: {req.goal or req.role}"
    out = _ai(career_agent.advise, question, req.user_id, req.role, req.experience, req.goal)
    if req.user_id:
        memory_store.update_profile(req.user_id, role=req.role or req.goal, goals=req.goal)
    return out


class SessionReq(BaseModel):
    session_id: str


class AnswerReq(BaseModel):
    session_id: str
    answer: str


# ---------------------------------------------------------------- website API
@app.post("/api/analyze")
async def analyze(resume: UploadFile = File(...), job_description: str = Form(...), user_id: str | None = Form(None)):
    if not job_description.strip():
        raise HTTPException(400, "Please paste a job description.")
    data = await resume.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    try:
        text = pdf_service.extract_text(data)
    except Exception:
        raise HTTPException(400, "Could not read that PDF. Please upload a valid, text-based PDF.")
    if len(text) < 50:
        raise HTTPException(400, "No text found in the PDF. Scanned/image PDFs are not supported yet.")
    return _analyze_text(text, job_description, user_id)


@app.post("/api/study-plan")
def study_plan(req: SessionReq):
    return _study_plan(req.session_id)


@app.post("/api/interview/start")
def interview_start(req: SessionReq):
    return _start_interview(req.session_id)


@app.post("/api/interview/answer")
def interview_answer(req: AnswerReq):
    return _answer_interview(req.session_id, req.answer)


@app.post("/api/career-advice")
def career_advice(req: CareerReq):
    return _career(req)


# ---------------------------------------------------------------- connector API (Copilot Studio)
def require_api_key(x_api_key: str | None = Header(default=None)):
    expected = config.get_secret("API_KEY")
    if not expected:
        raise HTTPException(503, "API_KEY is not configured on the server.")
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(401, "Invalid or missing API key.")


connector = APIRouter(prefix="/connector", dependencies=[Depends(require_api_key)], tags=["copilot-studio"])


class ResumeReviewReq(BaseModel):
    resume_text: str = Field(..., min_length=50, description="Plain text of the resume")
    job_description: str = Field(..., min_length=20)
    user_id: str | None = None


class InterviewReq(BaseModel):
    session_id: str
    answer: str | None = Field(None, description="Leave empty to start; provide to answer the current question")


class SkillGapReq(BaseModel):
    question: str
    session_id: str | None = None
    user_id: str | None = None


class ChatReq(BaseModel):
    message: str
    session_id: str | None = None
    user_id: str | None = None
    resume_text: str | None = None
    job_description: str | None = None


@connector.post("/resume-review", operation_id="ResumeReview", summary="Review a resume against a job description")
def c_resume_review(req: ResumeReviewReq):
    return _analyze_text(req.resume_text, req.job_description, req.user_id)


@connector.post("/interview", operation_id="Interview", summary="Start a mock interview or answer the current question")
def c_interview(req: InterviewReq):
    if req.answer and req.answer.strip():
        return _answer_interview(req.session_id, req.answer)
    return _start_interview(req.session_id)


@connector.post("/career-advice", operation_id="CareerAdvice", summary="Career roadmap, skills and certifications")
def c_career(req: CareerReq):
    return _career(req)


@connector.post("/skill-gap", operation_id="SkillGap", summary="Find missing skills for a target role or certification")
def c_skill_gap(req: SkillGapReq):
    s = _session(req.session_id) if req.session_id else {}
    return _ai(skill_gap_agent.analyze, req.question, req.user_id, s.get("review"), s.get("job_description", ""))


@connector.post("/study-plan", operation_id="StudyPlan", summary="Weekly study plan from missing skills")
def c_study(req: SessionReq):
    return _study_plan(req.session_id)


@connector.post("/chat", operation_id="Chat", summary="Free-form chat routed by the LangGraph supervisor")
def c_chat(req: ChatReq):
    return chat(req)


# ---------------------------------------------------------------- LangGraph chat (also used by the website)
@app.post("/api/chat")
def chat(req: ChatReq):
    if req.session_id:
        session, sid = _session(req.session_id), req.session_id
    else:
        session = {"user_id": req.user_id or ""}
        if req.resume_text and req.job_description:
            session.update(resume_text=req.resume_text, job_description=req.job_description)
        sid = session_store.create(session)
        session["id"] = sid
    result = _ai(agent_graph.run, req.message, session, req.user_id or session.get("user_id"))
    session_store.save(sid, result.get("session") or session)
    return {
        "session_id": sid,
        "intent": result.get("intent"),
        "reply": result.get("reply", ""),
        "data": result.get("data", {}),
    }


app.include_router(connector)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
