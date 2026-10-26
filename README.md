# RetireWise — Python Prototype

A working prototype of RetireWise built from the project proposal. It follows the
proposal's technical architecture (Figure 1) and user experience (Figure 2), with
**Streamlit standing in for the React/Next.js front end** so the whole prototype is Python.

```
Streamlit (prototype front end)   ← later replaced by React/Next.js
        │  HTTP (HTTPX)
        ▼
FastAPI back end  (backend/main.py)
   ├── Python calculation engine   (backend/calculator.py)
   ├── OpenAI API                  (backend/ai.py)
   └── PostgreSQL database         (backend/database.py, via SQLAlchemy)
        │
        ▼
     Results
```

Because Streamlit talks to FastAPI over HTTP instead of importing the code directly,
the back end you build now is exactly the one the React/Next.js front end will use later.

## Project layout

```
retirewise/
├── backend/
│   ├── main.py          FastAPI endpoints
│   ├── calculator.py    Retirement math (pure Python, easy to test)
│   ├── schemas.py       Pydantic models that validate requests
│   ├── ai.py            OpenAI explanation + offline fallback
│   └── database.py      SQLAlchemy models; PostgreSQL or SQLite
├── frontend/
│   └── app.py           Streamlit UI following Figure 2
├── tests/
│   ├── test_calculator.py   Pytest unit tests for the engine
│   └── test_api.py          Automated API tests (HTTPX)
├── .github/workflows/tests.yml   Runs Pytest on every push
├── Dockerfile           Image used by the API and Streamlit containers
├── docker-compose.yml   Starts PostgreSQL + API + Streamlit together
├── requirements.txt     Pinned versions so everyone installs the same thing
├── .env.example
├── .dockerignore
└── .gitignore
```

---

## Quick start with Docker (recommended for the team)

Docker gives every teammate the same Python version, the same packages and a real
PostgreSQL database, whether they're on Windows, macOS or Linux.

1. Install **Docker Desktop** (docker.com/products/docker-desktop) and open it.
   On Windows, accept the WSL 2 setup it offers.
2. From the project folder:

```bash
docker compose up --build
```

3. Open:
   - Streamlit app: http://localhost:8501
   - API docs: http://localhost:8000/docs

The first build takes a few minutes; later starts take seconds. Edits to files in
`backend/` and `frontend/` show up without rebuilding. Rebuild (`--build`) only after
changing `requirements.txt` or the `Dockerfile`.

| Task | Command |
|---|---|
| Start everything | `docker compose up --build` |
| Start in the background | `docker compose up -d` |
| View logs | `docker compose logs -f api` |
| Run the tests | `docker compose run --rm tests` |
| Stop | `docker compose down` |
| Stop and wipe the database | `docker compose down -v` |

To use OpenAI, put `OPENAI_API_KEY=sk-...` in `.env`; Compose reads it automatically.
The database URL is already set inside `docker-compose.yml`, so you don't need
`DATABASE_URL` in `.env` when using Docker.

If you'd rather not use Docker, follow Steps 1–8 below to run it directly with Python.

---

## Step 1 — Set up the environment (without Docker)

Requires Python 3.11+.

```bash
cd retirewise
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Both `DATABASE_URL` and `OPENAI_API_KEY` are optional. If left blank the app uses a
local SQLite file and a rule-based explanation, so you can run it immediately.

## Step 2 — Put it on GitHub

1. Create an empty repository on github.com named `retirewise` (no README, since you have one).
2. From the project folder:

```bash
git init
git add .
git commit -m "Initial RetireWise prototype"
git branch -M main
git remote add origin https://github.com/<your-username>/retirewise.git
git push -u origin main
```

3. Add teammates under **Settings → Collaborators**.
4. Suggested team workflow: one branch per feature, then a pull request into `main`.

```bash
git checkout -b feature/social-security-estimate
# ...make changes...
git add . && git commit -m "Add Social Security estimate"
git push -u origin feature/social-security-estimate
# open a Pull Request on GitHub
```

`.gitignore` keeps your `.env` (API keys and database password) out of GitHub.
The workflow in `.github/workflows/tests.yml` runs all Pytest tests automatically
on every push and pull request, so the team sees right away if a change breaks the math.

## Step 3 — The calculation engine (`backend/calculator.py`)

This is the core of RetireWise. For each year until retirement it:

1. Adds the employee contribution (`salary × contribution_rate`)
2. Adds the employer match (`salary × min(contribution_rate, match_cap) × match_rate`)
3. Grows the balance by the expected return
4. Raises the salary by the annual raise

It returns the final balance, how much came from contributions vs. match vs. growth,
the gap to the goal, and a year-by-year table for charts. It has no web or database
code, which is what makes it easy to test.

## Step 4 — The FastAPI back end (`backend/main.py`)

Run it:

```bash
uvicorn backend.main:app --reload
```

Open **http://127.0.0.1:8000/docs** for interactive API docs where you can try every endpoint.

| Method | Endpoint | Purpose (Figure 2 step) |
|---|---|---|
| GET | `/health` | Check the API is running |
| POST | `/projection` | Baseline projection + compare to goal |
| POST | `/scenario` | Baseline vs. what-if comparison |
| POST | `/explain` | AI explanation of results |
| POST | `/chat` | "Ask RetireWise" chat assistant |
| POST | `/scenarios` | Save a scenario to the database |
| GET | `/scenarios` | List saved scenarios |

`schemas.py` uses Pydantic to reject bad input automatically, e.g. a contribution
rate of 200% returns a 422 error before it ever reaches the calculator.

## Step 5 — The Streamlit front end (`frontend/app.py`)

In a **second terminal** (keep the API running in the first):

```bash
streamlit run frontend/app.py
```

It opens at http://localhost:8501 and walks through the Figure 2 flow:

1. **Enter financial information** — sidebar inputs
2. **Set retirement goal** — sidebar
3. **Receive baseline projection** — metrics + growth chart
4. **Compare projection to goal** — gap/surplus metric, goal line on the chart
5. **Explore what-if scenarios** — sliders for contribution, retirement age, returns
6. **Receive AI explanation** — button calls `/explain`
7. **Compare potential outcomes** — baseline vs. what-if chart and difference

### Ask RetireWise (AI chat assistant)

Section 7 of the app is a chat assistant that answers questions about the user's own
projection ("Am I on track?", "Am I getting my full employer match?"). It follows the
Customer Reply Assistant pattern from the Streamlit workshop:

| Workshop idea | In RetireWise |
|---|---|
| Chat with memory (`st.session_state`, `st.chat_message`, `st.chat_input`) | Conversation is stored in `st.session_state.messages` and the whole history is sent each turn |
| Tone selector | **Answer style**: Simple or Detailed |
| Sample mode vs live mode | **Response mode**: Sample (scripted, offline, free), Live (OpenAI), or Auto (live when a key is set) |
| Validation and `st.error` | Blank questions are rejected; errors show as a red banner |
| Failed requests never overwrite state | A turn is saved only after it succeeds, so errors never erase the conversation |
| Secrets kept out of code | The OpenAI key lives in `.env` and is used only by the back end |

The OpenAI call happens in the FastAPI back end (`ai.chat_reply`), not in Streamlit,
so the key never reaches the browser and the future React/Next.js front end can use
the same `/chat` endpoint.

## Step 6 — Connect PostgreSQL

1. Install PostgreSQL (postgresql.org/download) and create a database:
   ```bash
   createdb retirewise
   ```
2. In `.env`:
   ```
   DATABASE_URL=postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/retirewise
   ```
3. Restart uvicorn. The `scenarios` table is created automatically on startup.

## Step 7 — Connect the OpenAI API

1. Create a key at platform.openai.com.
2. In `.env`: `OPENAI_API_KEY=sk-...`
3. Restart uvicorn. The **Get AI explanation** button now uses the model in
   `OPENAI_MODEL`. The system prompt in `ai.py` keeps responses educational and
   avoids personalized investment advice. If the call fails, the app falls back to
   the rule-based explanation instead of crashing.

## Step 8 — Testing (Pytest, HTTPX, Postman)

**Pytest** (calculation engine + API):

```bash
pytest -v
```

`test_calculator.py` checks exactly what the proposal describes — that changes to
contribution rate, employer match, savings, and retirement age are reflected in the
projections — plus a hand-checkable zero-return case and match-cap edge cases.

**HTTPX**: `test_api.py` uses FastAPI's `TestClient` (built on HTTPX) to call every
endpoint, check valid and invalid requests, and confirm save/list works with the database.

**Postman** (manual testing): with uvicorn running, create a POST request to
`http://127.0.0.1:8000/projection`, set Body → raw → JSON:

```json
{
  "current_age": 25,
  "retirement_age": 65,
  "current_savings": 5000,
  "annual_salary": 55000,
  "contribution_rate": 0.04,
  "employer_match_rate": 0.5,
  "employer_match_cap": 0.06,
  "retirement_goal": 1000000
}
```

Tip: Postman can import the whole API from `http://127.0.0.1:8000/openapi.json`.

## Deploy to Render (public URL)

`render.yaml` tells Render to create three things from this repo:

| Render service | What it is | Address |
|---|---|---|
| `retirewise` | Streamlit app (share this link) | https://retirewise.onrender.com |
| `retirewise-api` | FastAPI back end | https://retirewise-api.onrender.com |
| `retirewise-db` | PostgreSQL database | internal only |

1. Push the latest code (including `render.yaml`) to GitHub.
2. Sign up at render.com with your GitHub account.
3. Click **New → Blueprint**, choose the `retirewise` repo, and click **Apply**.
   When asked for `OPENAI_API_KEY`, paste your key or leave it blank.
4. Wait for all three to show **Deployed** (the first build takes several minutes).
5. Open each service to see its real URL. If a name was taken, Render adds a suffix
   (e.g. `retirewise-api-x1y2.onrender.com`). In that case, open the **retirewise**
   service → **Environment**, set `RETIREWISE_API_URL` to the API's real URL, and save.

After that, every push to `main` redeploys automatically.

**Free tier limits:** services sleep after 15 minutes without visitors and take about
a minute to wake (open the app a few minutes before a demo). The free database expires
30 days after it's created, so upgrade it or recreate it if you need it longer.

**Custom domain (optional):** buy a domain from a registrar, then in the
**retirewise** service open **Settings → Custom Domains**, add it, and create the DNS
records Render shows you at your registrar.

## Ideas for next iterations

- Inflation-adjusted ("today's dollars") results
- Social Security estimate
- Monte Carlo simulation for a range of outcomes instead of one fixed return
- User accounts so saved scenarios belong to a person
- Deploy: the same Docker image runs on Render, Railway, Fly.io or AWS
- Swap Streamlit for React/Next.js — the API stays the same

*RetireWise provides educational estimates, not financial advice.*
