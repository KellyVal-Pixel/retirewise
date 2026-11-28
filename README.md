# RetireWise — Python Prototype

A working prototype of RetireWise built from the project proposal. It follows the
proposal's technical architecture (Figure 1) and user experience (Figure 2).

The front end is a **Streamlit** app (the proposal's UI wireframes are designed
separately in Miro). It talks to a FastAPI back end.

```
Streamlit front end  (frontend/app.py)
        │  HTTP (HTTPX)
        ▼
FastAPI back end  (backend/main.py)
   ├── Python calculation engine   (backend/calculator.py)
   ├── Rule-based assistant        (backend/ai.py)
   └── PostgreSQL database         (backend/database.py, via SQLAlchemy)
        │
        ▼
     Results
```

In Docker, Streamlit calls FastAPI over HTTP (`RETIREWISE_API_URL` is set). When that
setting is missing, as on Streamlit Community Cloud, Streamlit runs the same FastAPI app
inside itself, so the prototype can be hosted on its own. Any future front end can call
the same API.

**Accounts and plans:** users sign up with a username and password.

| | Free | Premium |
|---|---|---|
| Projections and what-if scenarios | ✅ | ✅ |
| Saved scenarios | Up to 3 | Unlimited |
| Assistant (explanations and chat) | Built-in, offline | Google Gemini (when set up) |

Upgrading is a **demo button with no payment**. The plan rules are enforced by the
FastAPI back end, so they can't be bypassed from the page.

## Project layout

```
retirewise/
├── backend/
│   ├── main.py          FastAPI endpoints
│   ├── calculator.py    Retirement math (pure Python, easy to test)
│   ├── schemas.py       Pydantic models that validate requests
│   ├── auth.py          Password hashing, login sessions, plan limits
│   ├── market.py        S&P 500 history 1928-2025 and market-cycle comparisons
│   ├── ai.py            Built-in assistant (all users) + Google Gemini (Premium)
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

The database URL is already set inside `docker-compose.yml`, so you don't need
`DATABASE_URL` in `.env` when using Docker.

If you'd rather not use Docker, follow Steps 1–7 below to run it directly with Python.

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

`DATABASE_URL` is optional. If left blank the app uses a local SQLite file, so you
can run it immediately.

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

`.gitignore` keeps your `.env` (including your database password) out of GitHub.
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
| GET | `/market-history` | Real 5- and 10-year S&P 500 cycles and slider presets |
| POST | `/market-cycle` | A plan vs. the same plan in a given market cycle |
| POST | `/auth/register` | Create an account (starts on Free) |
| POST | `/auth/login` | Log in; returns a session token |
| POST | `/auth/logout` | End the session |
| GET | `/me` | Username, plan and scenario usage |
| POST | `/me/upgrade`, `/me/downgrade` | Switch plans (demo, no payment) |
| POST | `/explain` 🔒 | Explanation of results (Gemini for Premium) |
| POST | `/chat` 🔒 | "Ask RetireWise" chat assistant (Gemini for Premium) |
| POST | `/scenarios` 🔒 | Save a scenario (Free: max 3) |
| GET | `/scenarios` 🔒 | List your saved scenarios |
| DELETE | `/scenarios/{id}` 🔒 | Delete one of your scenarios |

🔒 = needs a login. Send the token from `/auth/login` as the header
`Authorization: Bearer <token>`. In the `/docs` page, click **Authorize** and paste it.

**How accounts are stored:** passwords are hashed with PBKDF2-SHA256 and a random salt
(`auth.py`), so the database never holds anyone's real password. Each login creates a
random session token that lasts 7 days; the database stores only a hash of it. Each user
sees and deletes only their own scenarios.

`schemas.py` uses Pydantic to reject bad input automatically, e.g. a contribution
rate of 200% returns a 422 error before it ever reaches the calculator.

## Step 5 — The Streamlit front end (`frontend/app.py`)

```bash
streamlit run frontend/app.py
```

This runs the back end inside Streamlit, so you don't need uvicorn running. To use a
separately running API instead (as Docker does), set `RETIREWISE_API_URL` first, e.g.
`RETIREWISE_API_URL=http://127.0.0.1:8000`.

It opens at http://localhost:8501 on a **log in / create account** page. After
logging in, the sidebar shows your plan, scenario usage, **⭐ Upgrade to Premium** and
**Log out**, and the page walks through the Figure 2 flow:

1. **Enter financial information** — sidebar inputs
2. **Set retirement goal** — sidebar
3. **Receive baseline projection** — metrics + growth chart
4. **Compare projection to goal** — gap/surplus metric, goal line on the chart
5. **Explore what-if scenarios** — sliders for contribution, retirement age, returns
6. **Receive explanation** — the **Explain my results** button calls `/explain`
7. **Compare potential outcomes** — baseline vs. what-if chart and difference

### ☰ Menu

The three-line menu button in the top-left corner, right before the logo, opens
links that jump to each section (projection, what-if, explanation, saved scenarios,
market cycles), plus **Log out**.

### Compare to market cycles (section 7)

Tests the current plan, or any saved scenario (its **📊 Market test** button), against
a market cycle:

- **Cycle length:** 5 or 10 years.
- **Slider from −15% to +15%, 0 in the middle**, with **➖ / ➕** buttons for 1% steps:
  the market's average yearly return during the cycle. After the cycle, the scenario's
  own expected return resumes.
- **Past cycles:** presets taken from real S&P 500 history, e.g. the worst 5-year cycle
  (1928–1932, −12.7%/yr), the 2000s "lost decade" (−1.0%/yr), and the typical (median)
  cycle (+12.6%/yr for 5 years, +11.0%/yr for 10 years).
- **Results:** balance at the end of the cycle and at retirement compared with the plan,
  a chart, and a quick table for −10%, 0%, +10% and the typical cycle.

History comes from annual S&P 500 total returns (dividends included), 1928–2025,
published by Aswath Damodaran at NYU Stern. The cycle statistics are calculated in
`backend/market.py` from those yearly returns.

### Ask RetireWise (chat assistant)

A floating **💬 Ask RetireWise** bubble in the bottom-right corner opens a chat window
that answers questions about the user's own projection ("Am I on track?", "Am I getting
my full employer match?"). It follows the Customer Reply Assistant pattern from the
Streamlit workshop:

| Workshop idea | In RetireWise |
|---|---|
| Chat with memory (`st.session_state`, `st.chat_message`, `st.chat_input`) | The conversation is stored in `st.session_state.messages` and stays visible while the window is reopened |
| Sample (scripted) responses | Replies are templates in `ai.chat_reply`, chosen by keywords (match, on track, retire, returns, contributions) and filled in with the user's numbers |
| Validation and `st.error` | Blank questions are rejected; errors show as a red banner |
| Failed requests never overwrite state | A turn is saved only after it succeeds, so errors never erase the conversation |

The reply logic lives in the FastAPI back end (`/chat`), so any future front end can
use the same endpoint.

### Colors (green theme)

The app's colors live in `.streamlit/config.toml` (page, sidebar, buttons, sliders and
chart colors). Change a value there and refresh the page to see it. The two charts set
their line colors in `frontend/app.py` (the `color=[...]` part of each `st.line_chart`).

### Turning on Google Gemini for Premium

Without Gemini set up, everyone (including Premium) gets the built-in assistant.
Premium accounts use Gemini through the `google-genai` SDK in `backend/ai.py`. There are
two ways to connect it.

**Option 1: Gemini API key (simplest, works everywhere)**

1. Create a key at **aistudio.google.com/apikey**.
2. **Locally / Docker:** in `.env` set `GEMINI_API_KEY=your-key`, then run
   `docker compose up -d`.
3. **Streamlit Cloud:** open the app's **Settings → Secrets**, add
   `GEMINI_API_KEY = "your-key"` and save.

**Option 2: Vertex AI (your Google Cloud project)**

Set `GOOGLE_CLOUD_PROJECT` (and optionally `GOOGLE_CLOUD_LOCATION`, default `global`)
instead of an API key. Vertex AI also needs Google Cloud credentials: on your own computer,
run `gcloud auth application-default login`. Inside Docker or on Streamlit Cloud you'd need
a service-account key, so Option 1 is easier there.

The model defaults to `gemini-3.5-flash-lite`; change it with `GEMINI_MODEL` (for example
`gemini-3.8-flash`). Never put keys in code or commit them. If Gemini fails (bad key,
quota, network), Premium users automatically get the built-in answer with a short notice.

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

## Step 7 — Testing (Pytest, HTTPX, Postman)

**Pytest** (calculation engine + API):

```bash
pytest -v
```

`test_calculator.py` checks exactly what the proposal describes — that changes to
contribution rate, employer match, savings, and retirement age are reflected in the
projections — plus a hand-checkable zero-return case and match-cap edge cases.

**HTTPX**: `test_api.py` uses FastAPI's `TestClient` (built on HTTPX) to call every
endpoint. It covers sign-up and login rules, passwords never stored in plain text,
logged-out access being blocked, the Free 3-scenario limit, Premium being unlimited,
users only seeing their own scenarios, and Free vs. Premium assistant routing. Gemini is
replaced by a fake in these tests, so they need no key and cost nothing.
`test_gemini_sdk.py` additionally runs the real Gemini SDK against a local stand-in
server to check the exact request it sends.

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

## Share the prototype on Streamlit Community Cloud

Gives teammates a link like `https://retirewise.streamlit.app` with nothing to install.

1. Push the latest code to GitHub.
2. Go to **share.streamlit.io** and sign in with GitHub (authorize access to private
   repos if your repo is private).
3. Click **Create app** → **Yup, I have an app**.
4. Repository: `<your-username>/retirewise`, Branch: `main`,
   Main file path: `frontend/app.py`. Optionally set a custom **App URL**.
5. **Advanced settings** → Python version **3.12** → Save.
6. Click **Deploy** and wait a few minutes.

Every push to `main` updates the app automatically.

- **Private repo → private app.** Invite teammates with the **Share** button
  (top right of the app) by email; they sign in with Google or an emailed link. Your
  account can have only one private app at a time.
- **Accounts and saved scenarios:** without a `DATABASE_URL` secret they're kept in a
  temporary SQLite file that **disappears when the app restarts or goes to sleep**. To
  keep them, connect Supabase (below).

### Keep accounts permanently with Supabase (free)

1. In your Supabase project, click **Connect** (top of the dashboard) and choose
   **Session pooler**. Copy the connection string. It looks like
   `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-<n>-<region>.pooler.supabase.com:5432/postgres`.
   Use the Session pooler, not "Direct connection": the direct one needs IPv6.
2. Replace `[YOUR-PASSWORD]` with your **database password** (not your GitHub or Supabase
   login). Forgot it? Use **Reset database password** in the same dialog. If the password
   contains characters like `@ # ? & /` or spaces, reset it to letters and numbers only.
3. In Streamlit: **Manage app → ⋮ → Settings → Secrets**, add at the top:
   `DATABASE_URL = "postgresql://postgres.<project-ref>:<password>@aws-...:5432/postgres"`
   and **Save**, then **Reboot app**.
4. Create an account in the app. It now appears in Supabase under **Table Editor → users**
   (with the password stored only as a hash) and survives sleeps and redeploys.

The app creates its tables on first start and turns on **Row Level Security** for them,
so Supabase's public web API (the `anon` key) can't read accounts. The app itself
connects as the database owner and isn't affected. Docker keeps using its own local
PostgreSQL, so local test accounts stay separate from the cloud app's.
- Apps sleep after a period with no visitors; anyone opening the link can wake it.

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

*RetireWise provides educational estimates, not financial advice.*
