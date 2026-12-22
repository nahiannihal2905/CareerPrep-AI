# Connect CareerPrep AI to Copilot Studio

Prerequisite: the backend is deployed (`infrastructure/deploy.sh`) and `https://<your-host>/health` works.

## 1. Create the custom connector
1. Edit `infrastructure/connector/careerprep-openapi.yaml`: set `host:` to your Container App host name (no `https://`).
2. Go to **make.powerapps.com -> Custom connectors -> New custom connector -> Import an OpenAPI file**, name it `CareerPrep AI`, and upload the YAML.
3. On the **Security** tab choose **API Key**: parameter label `API Key`, parameter name `X-API-Key`, location `Header`.
4. **Create connector**, then on the **Test** tab create a connection with your API key (stored in Key Vault as `careerprep-api-key`) and test `ResumeReview`.

## 2. Create the copilot
1. **copilotstudio.microsoft.com -> Create -> New agent**, name it `CareerPrep AI Copilot`.
2. Instructions (paste):
   > You are CareerPrep AI, a career coach. You can review resumes against job descriptions, run mock interviews one question at a time, find skill gaps, give career roadmaps and certifications, and build weekly study plans. Always use the CareerPrep AI actions; do not invent answers. If you do not yet have the user's resume text and job description, ask for them first. Keep the session_id returned by Resume Review and reuse it for the interview, skill gap and study plan actions.

## 3. Add actions (Tools -> Add a tool -> Connector -> CareerPrep AI)
Add all six: **ResumeReview, Interview, CareerAdvice, SkillGap, StudyPlan, Chat**.

## 4. Create topics
| Topic | Trigger phrases | Action | Inputs |
|---|---|---|---|
| Resume Review | Review my resume; Score my resume; How well do I match this job | ResumeReview | Ask for `resume_text` and `job_description`; save `session_id` to a global variable |
| Mock Interview | Start a mock interview; Practice interview | Interview | `session_id` (global var); then loop: ask the user for an answer, call Interview with `answer`, show `feedback` and next `question` until `done` is true |
| Career Roadmap | Build a security architect roadmap; What certifications should I get | CareerAdvice | `goal`, `role`, `experience` (ask the user) |
| Skill Gap | What skills am I missing for SC-100; Skill gap analysis | SkillGap | `question` = user's message; `session_id` if set |
| Study Plan | Make me a study plan; Weekly learning plan | StudyPlan | `session_id` |

Simplest option: skip the topics and use only the **Chat** action as the fallback for unmatched questions. The LangGraph supervisor routes it for you.

> Copilot Studio cannot send a PDF to this connector. Ask users to paste their resume text, or collect the text from the website. A good pattern is: the website does the PDF upload, then hands the user a `session_id` they can paste into Copilot (the `Chat`/`Interview`/`StudyPlan` actions accept it).

## 5. Test (Step 25 scenarios)
1. "Review my resume" -> paste text and JD -> you get a score.
2. "Build security architect roadmap" -> roadmap, skills, certifications.
3. "What skills am I missing for SC-100?" -> gap list.

Flow being tested: Copilot -> connector -> API -> LangGraph -> RAG -> GPT -> back to the user.
