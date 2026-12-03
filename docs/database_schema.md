# Database Schema Documentation

CareerConnect AI uses **SQLAlchemy 2.0** with **SQLite** (`careerconnect.db`) for local development (8 GB RAM friendly) and supports PostgreSQL via `DATABASE_URL` in production.

## Entity Relationship Overview

```mermaid
erDiagram
    STUDENTS ||--o{ MOCK_INTERVIEW_SESSIONS : takes
    STUDENTS ||--o{ CALL_LOGS : participates
    STUDENTS ||--o{ CAMPAIGN_RECIPIENTS : targeted_in
    OUTBOUND_CAMPAIGNS ||--o{ CAMPAIGN_RECIPIENTS : contains

    STUDENTS {
        int id PK
        string student_id UK
        string full_name
        string phone_number UK
        string email UK
        string branch
        int graduation_year
        float cgpa
        int backlog_count
        bool has_active_backlog
        json technical_skills
        string preferred_job_role
        string placement_prep_status
        string preferred_language
        bool call_consent
        bool is_demo_data
    }

    PLACEMENTS {
        int id PK
        string drive_code UK
        string company_name
        string job_role
        text eligibility_criteria
        float min_cgpa
        int max_backlogs_allowed
        json eligible_branches
        json required_skills
        string salary_package
        string job_location
        date application_deadline
        date assessment_date
        date interview_date
        json selection_process
        string status
        bool is_demo_data
    }

    MOCK_INTERVIEW_SESSIONS {
        int id PK
        string session_id UK
        string student_id FK
        string job_role
        string difficulty
        string language
        string status
        int max_questions
        int questions_asked
        json qa_history
        float overall_score
        text final_summary
    }

    CALL_LOGS {
        int id PK
        string call_id UK
        string twilio_call_sid UK
        string student_id FK
        string drive_code
        string campaign_id
        int campaign_item_id
        string call_type
        string phone_number
        bool caller_verified
        bool callback_requested
        string language_used
        string status
        string outcome
        json transcript
        json stage_timestamps
        float stt_latency_ms
        float gemini_latency_ms
        float tts_latency_ms
        float total_processing_ms
        int duration_seconds
        int retry_count
        text error_details
    }

    OUTBOUND_CAMPAIGNS {
        int id PK
        string campaign_id UK
        string name
        string drive_code
        string purpose
        string status
        string idempotency_key UK
        int max_concurrency
        int rate_limit_per_minute
        int max_retries
        int total_recipients
        int pending_count
        int in_progress_count
        int completed_count
        int failed_count
        int cancelled_count
    }

    CAMPAIGN_RECIPIENTS {
        int id PK
        string campaign_id FK
        string student_id FK
        string phone_number
        string status
        int retry_count
        datetime next_retry_at
        string last_call_id
        text last_error
        json retry_history
    }
```

## Key Data Integrity Rules
- **Unique Campaign Student Constraint:** `campaign_recipients` enforces `UNIQUE (campaign_id, student_id)` (`uq_campaign_student`), preventing duplicate enqueues of the same student within a campaign.
- **Campaign Idempotency:** `outbound_campaigns.idempotency_key` is unique so repeated create requests safely return the existing campaign.
- **Consent Enforcement:** Automated outbound callers and campaign previews check `students.call_consent`.
- **SQLite Migration Helper:** `_ensure_sqlite_columns()` in [session.py](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/backend/app/database/session.py) safely adds newly introduced columns on startup without dropping existing rows.
