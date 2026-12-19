## Smart Hospital Management System

Full-stack hospital management SaaS demo with:

- **Backend**: FastAPI + PostgreSQL (`backend/`)
- **Frontend**: React + Vite (`frontend/`)
- **Panels**: Patient, Doctor, Reception (role-based)

### Backend

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate  # Windows
pip install -r requirements.txt
copy .env.example .env   # then set DATABASE_URL and JWT_SECRET_KEY
uvicorn main:app --reload --port 8000
```

Create the database once (local Postgres example): `createdb -U postgres statq`.
Tables are created automatically on startup. `GET /health/db` reports whether
PostgreSQL is reachable.

#### Moving existing data from MongoDB

```bash
pip install pymongo
python mongo_to_postgres.py --mongo-uri "mongodb+srv://..." --mongo-db statq
```

It copies everything (keeping ids) into `DATABASE_URL` in one transaction and
lists any records it had to skip because what they point to no longer exists.

API docs: `http://localhost:8000/docs`

### Frontend

```bash
cd frontend
npm install
npm run dev
```

App: `http://localhost:5173`

### Database changes (migrations)

Tables are defined in `backend/database.py`, and every change to them ships as an Alembic migration in `backend/migrations/versions/`. After changing a table:

```bash
cd backend
python -m alembic revision --autogenerate -m "add discharge summary"
```

Check the generated file, then commit it with your change. The backend applies pending migrations when it starts, so Render and Neon update on the next deploy. To apply them by hand, run `python -m alembic upgrade head`. The tests fail if `database.py` and the migrations don't match.

### Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

The tests run the real API against PostgreSQL. They keep everything in a separate `statq_test` schema that is emptied before each test, so your own data in the database is never touched. Locally they use the database in `DATABASE_URL`, but only if it is on your machine. To use another database, set `TEST_DATABASE_URL`.

GitHub Actions (`.github/workflows/ci.yml`) runs these tests on Python 3.10 and 3.13 against a fresh Postgres 17, and builds the frontend, on every push to `main` and every pull request.

### Notes

- Use **Register** to create patient/doctor/receptionist accounts. Patients can sign in at once;
  doctor and reception accounts wait until an admin approves them on the **Staff & accounts** page.
- Admins can't sign up on the website. Create the first admin from the `backend` folder (it asks for
  the email, name and password; for an existing account it offers to make it an admin):

  ```bash
  python create_admin.py                               # database in DATABASE_URL
  python create_admin.py --env-var NEON_DATABASE_URL   # another URL stored in backend/.env
  ```

- Admins can also disable and re-enable staff and patient accounts; a disabled user is signed out at once.
- Login redirects to the correct panel based on role.
- Emergency patients are surfaced at the top of queues, with basic wait-time estimation.
- There is no email delivery. A user who forgets their password asks reception, who issues a
  one-time reset code (valid 15 minutes) from the Reception dashboard; the user enters it on the
  Forgot Password page. Logged-in users can change their password from the header.

### Optional: Twilio SMS Notifications

To enable SMS on `NEW_APPOINTMENT`, `STATUS_UPDATED`, and "now serving soon" reminders, set:

```bash
SMS_ENABLED=true
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_FROM_NUMBER=+1XXXXXXXXXX
SMS_SOON_THRESHOLD_MINUTES=10
SMS_SOON_COOLDOWN_MINUTES=15
```

If these are not set, SMS functions are safely skipped.

### Deployment (Vercel + Render)

1. Deploy backend on Render

- Push this repo to GitHub.
- In Render, create a new Blueprint service and select this repo.
- Render will read `render.yaml` and create the FastAPI service.
- Create a PostgreSQL database (Neon or Supabase have free tiers; Render's free
  Postgres expires after 30 days) and set `DATABASE_URL` on the Render service.
- Set `CORS_ORIGINS` in Render to your frontend URL (for example `https://your-app.vercel.app`).

2. Deploy frontend on Vercel

- Import the same repo in Vercel.
- Set project root to `frontend`.
- Add environment variables:
  - `VITE_API_BASE_URL=https://<your-render-backend>.onrender.com`
  - `VITE_WS_URL=wss://<your-render-backend>.onrender.com/ws`
- Deploy.

3. Update backend CORS after frontend is live

- Set backend `CORS_ORIGINS` to include:
  - your Vercel URL
  - local dev URL (`http://localhost:5173`) if needed

