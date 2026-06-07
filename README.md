# Team RecoveryJet: Track 1 (Fonio.ai) Submission

**Appointment cancelled? Get back on track using RecoveryJet.**  
  
A submission for **START Hack Vienna '26**, built for the case provided by
**Fonio.ai**.

![RecoveryJet](./recoveryjet.jpeg)

---

## About

Currently, many practitioners suffer from losses due to short-term cancellations and expensive rescheduling processes. These are not only time intensive and stressful work for the assistants, but also lead to buildup and unsatisfied customers if not managed correctly.
RecoveryJet handles rescheduling appointments with minimal friction using our not so proprietary algorithm and likeable Fonio.ai's customer service agent with **unique** personalities while you and your employees can stay productive.

## The challenge

Cancellations of appointments lead to empty slots that lead to unused time, leading to loss in revenue. Especially for short-term cancellations, it is important to choose the most likely candidates that would accept the new slot. The main challenge, therefore, is to create an algorithm that picks the right candidates to call and leads to little to no dissatisfied customers due to edge cases, such as calling multiple people and responding to callbacks accordingly. This should also improve over time. Moreover, the agents should feel real and not annoy the customers.

## What we built

- **AI Ranking** of the waiting list: a scikit-learn model (with transparent heuristics as a fallback) evaluates which patient should be called first, including an explanation.
- **Fonio Call Loop**: free slot → best candidate is called automatically; the call result (incl. summary) returns via webhook and resolves the slot.
- **Three Call Roles / Agents**: *reschedule* (initial contact), *callback/retry* (callback if no one was reached and the slot is still free), and *taken* (callback "already taken").
- **Live Dashboard** With a weekly calendar, a pulsing indicator during a call, and an insights bar (saved slots, saved minutes, calls by outcome, acceptance rate).

## Demo

- Run locally (see "Getting started" below).
- The scriptable live call flow (Person 1 does not pick up → Person 2 declines → Person 3 accepts → Person 1 callback "already taken") is described under "Live Call Demo".


### Dashboard

Manage appointments and trigger the recovery flow.

![Dashboard](./docs/ui_dashboard2.png)

![Dashboard](./docs/mobile_1.png)
![Dashboard](./docs/mobile_2.png)



### Insights

Get insights into recovered appointments and saved time. 

![Insights](./docs/ui_insights.png)

![Dashboard](./docs/ai_1.png)
![Dashboard](./docs/ai_2.png)
Comparing Agents too!
---

## Getting started

### Prerequisites

- Docker + Docker Compose (for Postgres)
- Python 3.12 (3.10 also works locally) with the dependencies from `pyproject.toml`
- Node 20+ / npm (for the frontend)

### Setup

```bash
# 1. Clone repo
git clone https://github.com/railjet-enjoyers/recovery-jet
cd recovery-jet

# 2. Environment
cp .env.example .env
# Fill in values (see .env.example). DATABASE_URL port must match the DB container.

# 3. Frontend dependencies
docker compose up -d --build frontend api

# 4. Erstelle die Fonio Agenten und füge die Prompts aus /prompts hinzu. 

# 5. Start the application
docker compose up --build
```

### Run (lokal, dev)

```bash
# 1. Postgres in container (always start from the project folder so .env is read!)
docker compose up -d db

# 2. Backend (loads .env automatically; seeds mock data + optional demo scenario)
python -m uvicorn app.main:app --reload --port 8000

# 3. Frontend (second terminal)
cd client && npm run dev
```

Dashboard: die von Vite ausgegebene URL (i. d. R. `http://localhost:5173`, sonst `5174`).
API-Check: `http://localhost:8000/api/appointments` muss JSON liefern.

## Live Call Demo (Fonio)

1. Create **three agents** in the Fonio dashboard and paste the prompts from `prompts/`:
   - `FONIO_AGENT_ID` (reschedule) → `prompts/outbound/*`
   - `FONIO_CALLBACK_AGENT_ID` (retry) → `prompts/outbound/*` or `prompts/inbound/not_yet_taken/*`
   - `FONIO_TAKEN_AGENT_ID` (taken / "already taken") → `prompts/inbound/taken/*`
   Set the respective from numbers (`*_FROM_NUMBER`) in `.env`.
2. Enter **team numbers** in `demo_roster.json` (project root) — order = call order, the first person is called first. Template: copy `demo_roster.example.json`. `demo_roster.json` is git-ignored. (Tip: for the "no pickup" person, choose a number that really won't answer; for the acceptance, a reachable one.)
3. Make the **webhook** publicly accessible so Fonio can report the result back:
```bash
   ngrok http 8000
   ```
   Enter the `https://…ngrok…` URL + `/api/webhooks/fonio/call-result` in the Fonio dashboard. Optionally set `FONIO_WEBHOOK_SECRET` (same value here and in the dashboard).
4. **Flow** (click on the free demo slot in the dashboard):
   `Start Recovery Call` → Person 1 (does not pick up) → `Recovery` again → Person 2 (declines) → `Recovery` again → Person 3 (accepts, slot is assigned to them) → `Notify first candidate "already taken"` → Person 1 gets the taken-agent callback.

---

## Project structure
```
/app: Contains the core backend application logic and backend services.

/bruno: Includes Bruno API collections utilized for endpoint testing and request simulation.

/client: Houses the frontend application, assets, and user interface components.

/db: Contains database schemas, migration scripts, and related data configuration files.

/docs: Serves as the repository for project documentation, including architectural diagrams, initial brainstorming materials, and process records.

/prompts: Stores the system prompts utilized by the AI agents. These are modularized into three distinct profiles (including diverse personas, such as a polite agent and a colloquial "grumpy Viennese" agent). This separation into smaller, specialized prompts significantly improves processing efficiency and mitigates the risk of AI hallucination that frequently occurs with large, monolithic prompts exceeding 400 words.`
```

## Configuration

```bash
# Fonio agents. The reschedule agent handles the first/standard call; the
# callback agent is used when a prior attempt for the slot was unsuccessful
# (not answered / voicemail / hung up). Leave callback values empty to reuse
# the reschedule agent. Fill these from your Fonio account.
FONIO_API_KEY
FONIO_AGENT_ID
FONIO_FROM_NUMBER
FONIO_CALLBACK_AGENT_ID
FONIO_CALLBACK_FROM_NUMBER

# Real handset the demo candidate (Customer 1) is seeded with, so the live
# outbound call reaches a phone you control.
FONIO_DEMO_NUMBER

# Shared secret Fonio sends as `Authorization: Bearer <secret>` on webhooks.
# Leave empty to disable verification (local dev only).
FONIO_WEBHOOK_SECRET

# Local app / dev runs (host = localhost, the published db port)
DATABASE_URL

# Postgres credentials — used by docker compose (interpolated into the services).
# The api/migrate containers build their own DATABASE_URL from these (host = db).
POSTGRES_USER
POSTGRES_PASSWORD
POSTGRES_DB
```

## Assumptions

- We assume that basic information of the customer is available to Fonio.ai.
- Furthermore, we use a default calendar as we know that Fonio.ai has its own calendar and also works with the available ones as we found out on LinkedIn updates. 
- We also only focused on the cancellation, as the rebooking for the customer would be the same experience with Fonio.ai again and there is a WhatsApp chatbot for example, so it would just call this one again.
- We took into consideration that the time slots are each 30 min. This can be adjusted and a greedy algorithm can be quickly put in place to fill it time efficiently.
- We assumed that a beer at midnight might improve creativity. This got disproven and only led to leaked PII.

## Architecture
![Database Architecture](./docs/database_architecture.png)

The backend is a **FastAPI** service on **PostgreSQL**, which is accessed through the
**SQLAlchemy** ORM (models in [`app/models`](app/models)). The schema is owned by
plain SQL migrations in [`db/migrations`](db/migrations) `db/migrate.py` applies
the migrations. For local runs and tests the same models are created and used. 

Our entitities:

- **`client`** — a practice/tenant. Needed for statistics.

- **`customer`** — a patient belonging to a client. Contains a score: `flexibility` (0–1, `CHECK`-constrained), `birthdate`, `phone_number`, and
  `agent_learnings` (free-text notes the agent picks up from calls).

- **`appointment`** — a time-slot for a customer (`start_time` / `end_time`,
  `earliest_possible_date` - needed for rescheduling). Two booleans drive the whole flow: `cancelled` (the
  slot freed up and is up for recovery) and `recovering` (a recovery call is
  live — this is what pulses in the dashboard).

- **`recovery_call`** — one outbound attempt to fill a freed slot. It is anchored
  to **two** foreign keys: the `appointment` being recovered (so
  every attempt for one freed slot shares a key) and the `customer` who was
  called. It records the `result` (accepted, hung up, denied, ...) and `direction` (inbound / outound) enums, the call `start_time` /
  `end_time`, and the returned `transcript` + `summary`.

This shape keeps the core loop a few cheap queries: cancelling flips
`appointment.cancelled`, ranking reads each customer's appointments + call history
for the freed slot, a placed call sets `recovering` and inserts a pending
`recovery_call`, and the Fonio webhook updates that row by id — flipping the slot

This shape keeps the core loop a few cheap queries: cancelling flips
`appointment.cancelled`, ranking reads each customer's appointments + call history
for the freed slot, a placed call sets `recovering` and inserts a pending
`recovery_call`, and the Fonio webhook updates that row by id. The live insights (cancelled vs. recovered slots, minutes
saved, calls by outcome, acceptance rate) are derived straight from these tables.

## We enjoy trainspotting (and Loom Videos over Meetings **cough cough**)
![starting out](./docs/flipchart.png)
![starting out](./docs/small_whiteboard.png)

![Trainspotting](./docs/trainspotting.png)


---

## Team

- Luca Hartweger - (https://www.linkedin.com/in/luca-hartweger/)
- David Rapotz - (https://www.linkedin.com/in/david-rapotz/)
- Tobias Kendlbacher - (https://www.linkedin.com/in/kendlbat/)
- Andreas Stettin - (https://www.linkedin.com/in/andreas-stettin/)

## Submission

- Track: **Fonio.ai**.
- Submitted to the START Hack Vienna '26 GitHub organisation.

## License

Released under the MIT License — see [`LICENSE`](LICENSE).
