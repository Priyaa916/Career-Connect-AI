# Deployment, Testing & Verification Guide

## 1. Local Full-Stack Setup (Backend + Frontend)

### Backend (FastAPI + SQLite)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Swagger API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/api/v1/health`

### Frontend (React + Vite)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\frontend
npm install
npm run dev
```
- Dashboard URL: `http://localhost:5173`
- Optional `frontend/.env`: copy `frontend/.env.example` to set `VITE_API_BASE_URL` and `VITE_ADMIN_API_KEY`.

### Local Twilio Webhook Testing with ngrok
```powershell
ngrok http 8000
```
Set `PUBLIC_BASE_URL=https://<your-ngrok-domain>.ngrok-free.app` and `TWILIO_VALIDATE_WEBHOOKS=true` in `.env`, then set Twilio's incoming Voice webhook to `https://<your-ngrok-domain>.ngrok-free.app/api/v1/twilio/inbound`.

---

## 2. Production Deployment (Render)

A ready-to-use Blueprint is provided in [render.yaml](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/render.yaml):
1. **Backend Web Service:** Root `backend`, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/api/v1/health`.
2. **PostgreSQL:** Attach a managed PostgreSQL instance and set `DATABASE_URL=postgresql://...`.
3. **Frontend Static Site:** Root `frontend`, build `npm install && npm run build`, publish `dist/`, set `VITE_API_BASE_URL=https://<backend-url>/api/v1`.
4. **Optional Distributed Workers (Redis + Celery):** Provision Redis (`REDIS_URL` / `CELERY_BROKER_URL`) and run:
   ```bash
   celery -A app.workers.celery_app.celery_app worker --loglevel=info --concurrency=10
   ```
   *(Add `celery>=5.4.0` and `redis>=5.0.0` in production environments.)*

---

## 3. Automated Testing & Load Testing

```powershell
# Backend Pytest (30 tests across Phases 1-5)
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend production build & lint
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\frontend
npm run build
npm run lint

# Locust load test (against running FastAPI server; no real phone calls placed)
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI
.\backend\.venv\Scripts\locust.exe -f load_testing\inbound_load_test.py --headless -u 25 -r 5 -t 15s --host http://127.0.0.1:8000
```

---

## 4. Provider Free-Tier & Limit Notes
- **Google Gemini API:** Free tier enforces per-minute RPM/TPM limits; `GeminiService` handles `429` with backoff and deterministic DB-grounded fallback.
- **Sarvam AI:** Subscription key billed per audio/character quota; local validation prevents empty/oversized uploads and `/voice/health` consumes zero credits.
- **Twilio Programmable Voice:** Trial accounts require verified caller IDs and prepend a trial announcement; English calls default to `Polly.Joanna-Neural` (`en-US` female voice), while Hindi/Hinglish calls use Sarvam AI `bulbul:v3`.
