# CareerConnect AI — Simulated / Mock Call Transcripts (Evidence Set)

> **[SIMULATED / MOCK EVIDENCE — NOT REAL PSTN CALLS]**  
> All five call transcripts below are **synthetic demonstration transcripts** illustrating CareerConnect AI's verified bilingual conversation flows, Twilio webhook handling, grounded database retrieval, and graceful fallback behavior. No real phone calls or live carrier recordings are represented here. Live PSTN call recordings remain **Pending** active Twilio carrier verification.

---

## Transcript 1 — `[MOCK]` Inbound Verified Student Placement Eligibility Query (English)

- **Label:** `[MOCK / SIMULATED TRANSCRIPT — NOT A REAL PSTN CALL]`
- **Call ID:** `mock-call-001` (`Simulated Call SID: CA_MOCK_SIM_0001`)
- **Call Type:** Inbound
- **Student:** `CC2027001` (Verified via registered phone `+919000000101`)
- **Language:** `English` (`en-IN`)
- **Timestamps:** `2026-12-03T10:05:00Z` -> `2026-12-03T10:06:18Z` (`Duration: 78s`)
- **Status / Outcome:** `completed` / `guidance_delivered`

| Timestamp (UTC) | Speaker | Utterance |
| --- | --- | --- |
| `10:05:00` | **CareerConnect AI** | Hello! Welcome to CareerConnect AI, your campus placement assistant. We verified your student profile (`CC2027001`). How can I help you today with placement drives, career roadmaps, or mock interview practice? |
| `10:05:09` | **Student (`CC2027001`)** | Hi, which upcoming placement drives match my profile right now? |
| `10:05:13` | **CareerConnect AI** | Based on your profile in our database, you meet eligibility criteria for **ApexNova Systems** (`DRV-2027-001`, 11.5 LPA) and **VortexAI Labs** (`DRV-2027-002`, 15.0 LPA). Would you like round details or preparation tips for either company? |
| `10:05:31` | **Student (`CC2027001`)** | Yes, what should I focus on before the ApexNova Systems technical round? |
| `10:05:35` | **CareerConnect AI** | Are you more comfortable revising **Java**, **Python**, or **Full Stack** topics first? Let's start with your strongest area so we can target your weak spots effectively. |
| `10:05:49` | **Student (`CC2027001`)** | Java. I know basics, what should I revise next? |
| `10:05:53` | **CareerConnect AI** | Great choice! Focus next on **OOP principles, Collections Framework (`HashMap` internals), Exception Handling, and SQL joins**, plus two medium DSA array/string problems daily. Would you like a quick mock question on Java? |
| `10:06:10` | **Student (`CC2027001`)** | No, that helps a lot. Thank you, goodbye! |
| `10:06:14` | **CareerConnect AI** | You're welcome! Best of luck with your upcoming drives. Goodbye! *(Hangup)* |

---

## Transcript 2 — `[MOCK]` Inbound Verified Student Drive Guidance (Hindi / Devanagari & Devanagari-Romanized STT)

- **Label:** `[MOCK / SIMULATED TRANSCRIPT — NOT A REAL PSTN CALL]`
- **Call ID:** `mock-call-002` (`Simulated Call SID: CA_MOCK_SIM_0002`)
- **Call Type:** Inbound
- **Student:** `CC2027002` (Verified via registered phone `+919000000102`)
- **Language:** `Hindi` (`hi-IN`)
- **Timestamps:** `2026-12-03T10:15:00Z` -> `2026-12-03T10:16:12Z` (`Duration: 72s`)
- **Status / Outcome:** `completed` / `guidance_delivered`

| Timestamp (UTC) | Speaker | Utterance |
| --- | --- | --- |
| `10:15:00` | **CareerConnect AI** | Hello! Welcome to CareerConnect AI. You are verified under profile `CC2027002`. Aap English, Hindi, ya Hinglish mein baat kar sakte hain. How can I assist you? |
| `10:15:10` | **Student (`CC2027002`)** | नमस्ते, क्या मैं बता सकता हूँ कि मेरे लिए कौन से प्लेसमेंट ड्राइव्स उपलब्ध हैं? *(Hindi speech recognized by Sarvam STT `hi-IN`)* |
| `10:15:14` | **CareerConnect AI** | नमस्ते! डेटाबेस के अनुसार आप **ApexNova Systems** (`DRV-2027-001`, 11.5 LPA) और **CloudCraft Digital** (`9.8 LPA`) के लिए eligible हैं। क्या आप इनमें से किसी कंपनी के इंटरव्यू पैटर्न के बारे में जानना चाहेंगे? |
| `10:15:36` | **Student (`CC2027002`)** | हाँ, CloudCraft Digital की तैयारी कैसे करूँ? |
| `10:15:40` | **CareerConnect AI** | तैयारी के लिए सबसे पहले बताइए कि आप किस role के लिए ज़्यादा confident हैं — Frontend/Full Stack, Backend APIs, या SQL और Cloud basics? उसी हिसाब से मैं आपको स्टेप-बाय-स्टेप प्लान दूँगी। |
| `10:15:58` | **Student (`CC2027002`)** | धन्यवाद, मुझे सब समझ आ गया। |
| `10:16:02` | **CareerConnect AI** | बहुत बढ़िया! अपनी तैयारी जारी रखिए और कोई सवाल हो तो फिर कॉल कीजिए। धन्यवाद! *(Hangup)* |

---

## Transcript 3 — `[MOCK]` Outbound Placement Notification Campaign Call (Hinglish)

- **Label:** `[MOCK / SIMULATED TRANSCRIPT — NOT A REAL PSTN CALL]`
- **Call ID:** `mock-call-003` (`Simulated Call SID: CA_MOCK_SIM_0003`)
- **Call Type:** Outbound (Campaign Alert for `DRV-2027-001`)
- **Student:** `CC2027003` (`+919000000103`, `call_consent: true`)
- **Language:** `Hinglish` (`hi-IN` / bilingual)
- **Timestamps:** `2026-12-03T11:00:00Z` -> `2026-12-03T11:00:54Z` (`Duration: 54s`)
- **Status / Outcome:** `completed` / `drive_notified_and_answered`

| Timestamp (UTC) | Speaker | Utterance |
| --- | --- | --- |
| `11:00:00` | **CareerConnect AI** | Hello! This is an automated placement notification from CareerConnect AI for profile `CC2027003`. You are eligible for the upcoming **ApexNova Systems** (`DRV-2027-001`, **11.5 LPA**) placement drive. Would you like registration details or preparation tips? |
| `11:00:14` | **Student (`CC2027003`)** | Haan please, registration ka process kya hai aur CGPA criteria kya hai? |
| `11:00:18` | **CareerConnect AI** | Registration campus placement portal ke through hota hai, aur is drive ka minimum CGPA database records ke according applicable hai. Kripya portal par apna updated resume upload karke deadline se pehle confirm kar lein. Aur koi sawal hai? |
| `11:00:42` | **Student (`CC2027003`)** | Nahi bas yahi jaanna tha, thanks! |
| `11:00:46` | **CareerConnect AI** | Thank you for confirming! All the best for **ApexNova Systems**. Goodbye! *(Hangup)* |

---

## Transcript 4 — `[MOCK]` Inbound Unverified Caller General Career Guidance & Voice Mock Question (English)

- **Label:** `[MOCK / SIMULATED TRANSCRIPT — NOT A REAL PSTN CALL]`
- **Call ID:** `mock-call-004` (`Simulated Call SID: CA_MOCK_SIM_0004`)
- **Call Type:** Inbound
- **Student:** `Unverified Caller` (`+919999988888`, `student_id: null` — personal student data protected)
- **Language:** `English` (`en-IN`)
- **Timestamps:** `2026-12-03T11:20:00Z` -> `2026-12-03T11:21:05Z` (`Duration: 65s`)
- **Status / Outcome:** `completed` / `general_guidance_delivered`

| Timestamp (UTC) | Speaker | Utterance |
| --- | --- | --- |
| `11:20:00` | **CareerConnect AI** | Hello! Welcome to CareerConnect AI. We could not match your phone number to a student profile, so I cannot access personal records, but I can still help with general placement preparation, career roadmaps, and practice questions. What would you like to work on? |
| `11:20:14` | **Caller (Unverified)** | Can you ask me one Python interview practice question? |
| `11:20:18` | **CareerConnect AI** | Sure! Here is a core Python question: *"What is the difference between a list and a tuple in Python, and when would you choose one over the other in production code?"* Take a moment and share your answer. |
| `11:20:36` | **Caller (Unverified)** | Lists are mutable and tuples are immutable, so tuples are safer for fixed records and can be dictionary keys. |
| `11:20:41` | **CareerConnect AI** | Spot on! Mentioning hashability for dictionary keys and immutability is exactly what interviewers look for. Would you like another question or a quick Python study roadmap? |
| `11:20:57` | **Caller (Unverified)** | No thanks, that's all for now! |
| `11:21:01` | **CareerConnect AI** | Keep up the momentum! Feel free to call back anytime. Goodbye! *(Hangup)* |

---

## Transcript 5 — `[MOCK]` Inbound Silence / Unclear Speech Recovery & Graceful Fallback (English)

- **Label:** `[MOCK / SIMULATED TRANSCRIPT — NOT A REAL PSTN CALL]`
- **Call ID:** `mock-call-005` (`Simulated Call SID: CA_MOCK_SIM_0005`)
- **Call Type:** Inbound
- **Student:** `CC2027005` (Verified via `+919000000105`)
- **Language:** `English` (`en-IN`)
- **Timestamps:** `2026-12-03T11:40:00Z` -> `2026-12-03T11:40:44Z` (`Duration: 44s`)
- **Status / Outcome:** `completed` / `silence_fallback_handled`

| Timestamp (UTC) | Speaker | Utterance |
| --- | --- | --- |
| `11:40:00` | **CareerConnect AI** | Hello! Welcome to CareerConnect AI. Profile `CC2027005` is verified. How can I help you today? |
| `11:40:08` | **Student (`CC2027005`)** | *(No speech / timeout triggered `POST /api/v1/twilio/silence/{call_id}`)* |
| `11:40:14` | **CareerConnect AI** | I didn't catch that. Are you calling to check upcoming drives, get career guidance, or practice interview questions? |
| `11:40:23` | **Student (`CC2027005`)** | Sorry, bad signal — can I still register if I have a current backlog? |
| `11:40:27` | **CareerConnect AI** | According to our placement FAQ rules, backlog allowance depends on each company's drive policy — several drives require zero active backlogs while others permit up to 1 cleared/pending subject. Let's check your eligible drives on the student portal or with the placement coordinator. |
| `11:40:39` | **Student (`CC2027005`)** | Got it, thank you! |
| `11:40:42` | **CareerConnect AI** | Glad to help! Goodbye! *(Hangup)* |
