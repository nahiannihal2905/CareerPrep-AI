# CareerPrep-AI
Azure OpenAI, LangGraph and RAG-based AI assistant with vector search. 

Upload a resume PDF, paste a job description, and get a match score. Then pick Mock interview or Study plan.

## Run locally

1. Create a virtual environment and install the dependencies:
```bash
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

2. Go into .env

3. Open the `.env` file and fill in these two values, then save it:
   - `AZURE_OPENAI_ENDPOINT`
   - `AZURE_OPENAI_KEY`

4. Index the knowledge base:
```bash
python -m app.rag.question_bank
```

5. Start the app:
```bash
uvicorn app.main:app --reload
```
Open http://localhost:8000 for the website, or http://localhost:8000/docs for the API.
