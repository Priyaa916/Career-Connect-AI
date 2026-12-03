# CareerConnect AI
### Your AI-Powered Bilingual Career & Placement Assistant

CareerConnect AI is an AI-powered career guidance and campus placement assistance platform designed for engineering students. It combines a conversational AI voice assistant, personalized career roadmaps, mock interviews, placement eligibility matching, and automated placement notifications in one platform.

The system supports English, Hindi, and Hinglish interactions, helping students access career and placement information through both text and voice.

---

## ✨ Key Features

### 🎙️ AI Voice Assistant
- Bilingual voice interactions in English, Hindi, and Hinglish.
- Speech-to-text using Sarvam AI.
- AI-powered conversational responses using Google Gemini.
- Text-to-speech with playable audio responses.
- Session-based conversation memory.

### 🎯 Career Guidance
- Personalized career roadmaps.
- Role-based recommendations for Software Development, Java, Python, Full Stack, AI/ML, and Data Analytics.
- Project recommendations and skill improvement suggestions.
- Placement-related FAQ retrieval.

### 💼 Placement Management
- Student and placement drive management.
- Student eligibility matching based on placement criteria.
- CSV-based student data import.
- Placement drive and eligibility tracking.

### 🧠 AI Mock Interviews
- Interactive mock interview sessions.
- One-question-at-a-time interview flow.
- Technical knowledge, communication, and answer-quality scoring.
- Personalized feedback and improvement suggestions.

### 📞 Voice Calling & Campaign Management
- Twilio-based inbound and outbound calling integration.
- Consent-based placement notifications.
- Automated campaign creation and management.
- Call history, transcripts, and status tracking.
- Retry handling and concurrency management.

### 📊 Interactive Admin Dashboard
- Overview dashboard with key statistics.
- Student and placement management.
- Voice assistant interface.
- Mock interview management.
- Campaign monitoring and analytics.
- Call logs and system health monitoring.

---

## 🛠️ Technology Stack

| Component | Technologies |
|---|---|
| Frontend | React.js, Vite, JavaScript, CSS |
| Backend | Python, FastAPI |
| Database | SQLAlchemy, SQLite |
| AI Integration | Google Gemini API |
| Speech Recognition | Sarvam AI STT |
| Speech Generation | Sarvam AI TTS |
| Telephony | Twilio Programmable Voice |
| Background Processing | Celery, Redis (optional) |
| Testing | Pytest |
| Load Testing | Locust |
| Deployment | Render, Vercel |

---

## 🏗️ System Architecture

```text
                 STUDENT
                    |
                    v
          React Admin Dashboard
                    |
                    v
              FastAPI Backend
                    |
          +---------+----------+
          |         |          |
          v         v          v
       Gemini    Database   Twilio
          |      SQLite/       |
          |     PostgreSQL     |
          v                    |
    Career Guidance             |
    & AI Responses              |
          |                    |
          +---------+----------+
                    |
                    v
              Sarvam AI
             STT / TTS
                    |
                    v
           Voice Interaction
```

---

## 📂 Project Structure

```text
Career-Connect-AI/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── database/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── voice/
│   │   └── workers/
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── services/
│   └── package.json
│
├── data/
│   ├── faqs.json
│   ├── placements.json
│   └── students.csv
│
├── docs/
├── load_testing/
├── .env.example
├── render.yaml
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10+
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/Priyaa916/Career-Connect-AI.git
cd Career-Connect-AI
```

### 2. Configure Environment Variables

Create a `.env` file in the project root using the example file:

```powershell
Copy-Item .env.example .env
```

Add your API credentials to `.env` as required:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash

SARVAM_API_KEY=your_sarvam_api_key
SARVAM_STT_MODEL=saaras:v4
SARVAM_TTS_MODEL=bulbul:v3

TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_PHONE_NUMBER=your_twilio_phone_number

PUBLIC_BASE_URL=your_public_backend_url
```

Configure additional variables from `.env.example` when required.

**Important:** Never commit your `.env` file or expose API credentials publicly.

### 3. Run the Backend

Open a terminal:

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Start the backend:

```powershell
uvicorn app.main:app --reload
```

Backend API:

`http://127.0.0.1:8000`

Interactive API documentation:

`http://127.0.0.1:8000/docs`

### 4. Run the Frontend

Open another terminal:

```powershell
cd frontend

npm install

npm run dev
```

Frontend dashboard:

`http://localhost:5173`

---

## 🧪 Testing

The backend includes automated tests covering the major application components (with external Twilio, Sarvam AI, and Gemini calls simulated against local mocks so no real PSTN charges occur).

Run the tests:

```powershell
cd backend

pytest -v
```

The project currently includes **37 automated backend tests**, including dedicated simulated telephony tests in `backend/tests/test_submission_telephony.py`.

Load testing is available through:
- **Locust API suite:** `locust -f load_testing/inbound_load_test.py --headless -u 25 -r 5 -t 15s --host http://127.0.0.1:8000`
- **3 Simultaneous Call Workflows (Python async):** `backend/.venv/Scripts/python.exe load_testing/three_call_workflows_load_test.py --waves 5`

Continuous Integration is configured in [.github/workflows/ci.yml](.github/workflows/ci.yml) (backend `pytest` + frontend `npm run lint` and `npm run build`).

---

## 📚 Documentation

Detailed technical documentation is available in the `docs/` directory:

- [Submission Technical Report (<= 6 pages)](docs/technical_report.md)
- [System Architecture Diagram (SVG)](docs/architecture_diagram.svg)
- [Architecture Overview](docs/architecture.md)
- [Database Schema](docs/database_schema.md)
- [Voice Pipeline](docs/voice_pipeline.md)
- [Outbound Campaign Workflow](docs/campaign_workflow.md)
- [Failure Handling and Recovery](docs/failure_handling.md)
- [Deployment and Testing](docs/deployment_and_testing.md)
- [Locust Load Testing Report](docs/load_test_report.md)
- [3-Call Concurrent Workflows Load Test Report](docs/three_call_load_test_report.md)
- [Mock Call Transcripts (Simulated Evidence)](docs/mock_call_transcripts.md)
- [Scalability](docs/scaling.md)

---

## 🌐 Live Demo

Experience CareerConnect AI:

- **Live Website:** https://careerconnect-ai-frontend-65p2.onrender.com
- **Backend API:** https://careerconnect-ai-backend.onrender.com
- **API Documentation (Swagger):** https://careerconnect-ai-backend.onrender.com/docs

Explore the interactive dashboard, bilingual AI career assistance, placement information, mock interviews, and call management features.

> Note: The application uses fictional demonstration student and placement data. Real PSTN telephony integration requires configured Twilio credentials and a provisioned phone number.



---

## 👩‍💻 Developer

**Priya Malik**

B.Tech – Computer Science & Engineering (Artificial Intelligence)

Meerut Institute of Engineering & Technology

GitHub: [@Priyaa916](https://github.com/Priyaa916)

---

### CareerConnect AI
*Connecting students with better career opportunities through AI.*