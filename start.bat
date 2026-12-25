start "api" cmd /k ".venv\Scripts\activate && python -m uvicorn api.main:app --reload"
start "web" cmd /k "cd web && npm run dev"
