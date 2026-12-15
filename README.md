# Manulator

Upload a photo or scan of a historical manuscript page. Manulator finds and reads the lines,
helps you correct them, translates and summarizes the text, and lets you share the result.

Team project for the Advanced Software Engineering course (Swiss Joint Master of Computer Science,
University of Bern).

## Tech stack

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS
- **Backend:** FastAPI (Python 3.12), managed with uv
- **Database, login and file storage:** Supabase (PostgreSQL)
- **ML service:** FastAPI with Kraken (finding and reading the lines, fine-tuned model), a ByT5
  model (correction), translation models from Hugging Face, and Claude, Gemini or a local model
  (classes and summaries)

## Project structure

```
frontend/   Next.js app (port 3000)
backend/    FastAPI app, talks to Supabase and the ML service (port 8000)
ml/         FastAPI service that runs the models (port 8001)
docs/       documentation: architecture, database, research (start at docs/README.md)
Presentations/  slides of the presentations
```

The browser talks to the backend, and to Supabase directly for login and the profile. Only the backend calls the ML service.

## Getting started

### 1. Requirements

- [Git](https://git-scm.com/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), installed and **running**
- Several GB of free disk space (the ML image and the models are large)

For the manual start without Docker you need [Node.js](https://nodejs.org/) 20.9 or newer and
[uv](https://docs.astral.sh/uv/getting-started/installation/) instead.

### 2. Get the code

```bash
git clone https://github.com/nlklfor/manulator.git
cd manulator
```

### 3. Create the `.env` files

Each part reads its settings from its own `.env` file. Copy the example files and fill in the values.
Every variable is explained in the example file.

| Copy | To | Needed for |
| --- | --- | --- |
| `frontend/.env.example` | `frontend/.env.local` | always (Supabase URL and publishable key) |
| `backend/.env.example` | `backend/.env` | always (Supabase URL and secret key) |
| `ml/.env.example` | `ml/.env` | classes, summaries, translation and correction (API keys, Hugging Face token) |

```bash
# macOS / Linux
cp frontend/.env.example frontend/.env.local
cp backend/.env.example backend/.env
cp ml/.env.example ml/.env
cp .env.example .env
```

```powershell
# Windows (PowerShell)
Copy-Item frontend/.env.example frontend/.env.local
Copy-Item backend/.env.example backend/.env
Copy-Item ml/.env.example ml/.env
Copy-Item .env.example .env
```

**Where the values come from:**

- **Reviewers:** use the values we sent you with the hand-in. They connect to our Supabase project.
- **Your own Supabase project:** create a free project at [supabase.com](https://supabase.com) and
  follow [docs/database.md](docs/database.md) (run the setup SQL, create the `uploads` and `avatars`
  storage buckets). The keys are in the Supabase Dashboard under Project Settings.

The `.env` next to `docker-compose.yml` sets where the app is opened (`FRONTEND_URL`) and where the
browser reaches the backend (`BACKEND_URL`). The defaults work at `localhost`; to open the app from
other computers or in production, set both to this computer's address or domain.

Never commit the `.env` files; they are git-ignored.

### 4. Start everything with Docker

```bash
docker compose up --build
```

The first start takes several minutes (it installs everything and builds the images). Wait until the
logs show the frontend as ready, then open:

| URL | What |
| --- | --- |
| http://localhost:3000 | Manulator |
| http://localhost:8000/docs | Backend API docs |
| http://localhost:8001/docs | ML service API docs |

Docker starts the ML service, the backend and the frontend together. Code changes reload
automatically. Stop everything with `Ctrl+C` or `docker compose down`.

The first transcription of a page takes longer, because the model is downloaded from Hugging Face then.

### 5. Log in

Create an account on the start page (you get a confirmation email), or use the demo account:

- **Email:** TODO
- **Password:** TODO

Then upload a page and click **Transcribe**. Test pages with their correct text are described in
[ml/test_pages/charters/](ml/test_pages/charters/README.md) (the images are on our shared Drive).

### Useful Docker commands

```bash
docker compose up --build                        # after pulling: rebuild when dependencies changed
docker compose up --build --renew-anon-volumes   # if packages still seem old (see Troubleshooting)
docker compose restart ml                        # after changing ml/.env
docker compose logs -f backend                   # follow the logs of one service
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up   # optional: use an NVIDIA GPU
```

### Manual start (without Docker)

Start the three parts in this order, each in its own terminal, from the repository folder:

```bash
# 1. ML service (port 8001)
cd ml
uv sync
uv run uvicorn app.main:app --reload --port 8001

# 2. Backend (port 8000)
cd backend
uv sync
uv run uvicorn app.main:app --reload

# 3. Frontend (port 3000)
cd frontend
npm install      # also sets up the git hooks (Husky)
npm run dev
```

More details: [frontend](frontend/README.md), [backend/README.md](backend/README.md), [ml/README.md](ml/README.md).

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Cannot connect to the Docker daemon` or `docker: command not found` | Start Docker Desktop and wait until it says it is running. |
| Login, register or upload fails | A `.env` file is missing or empty. Check step 3, then restart (`docker compose up`). |
| `npm error enoent Could not read package.json` | You are in the wrong folder. Run npm commands in `frontend/`. |
| `ModuleNotFoundError` in the `ml` or `backend` log, or the frontend runs an old version after pulling | Docker keeps the installed packages in separate volumes. Run `docker compose down`, then `docker compose up --build --renew-anon-volumes`. |
| "Could not detect the classes" in the upload form | `ml/.env` has no API key for `CLASSIFIER_MODEL`. You can still fill in the classes yourself. |
| Translation or correction fails | `HF_TOKEN` in `ml/.env` is missing or has no access to the private models. |
| A code change does not show up in the browser on Windows | Run `docker compose restart frontend` and reload the page. |
| Port 3000, 8000 or 8001 is already in use | Stop the other program (or an old `npm run dev` / `uvicorn`) that uses the port. |

## Workflow

### Branches

- `main`: stable version, updated at the end of each sprint
- `dev`: integration branch, all pull requests go here
- one branch per task, created from `dev`: `feature/12-upload-page`, `fix/18-zoom-bug`, `docs/...`, `chore/...`

Open a pull request into `dev`. It needs a green CI check and one approval before merging.

### Commit messages

We use [Conventional Commits](https://www.conventionalcommits.org): `<type>: <short description>`

| Type       | Use for                          | Example                               |
| ---------- | -------------------------------- | ------------------------------------- |
| `feat`     | a new feature                    | `feat: add page upload form`          |
| `fix`      | a bug fix                        | `fix: correct zoom reset in viewer`   |
| `docs`     | documentation                    | `docs: add architecture diagram`      |
| `style`    | formatting only                  | `style: format viewer component`      |
| `refactor` | code change without new behavior | `refactor: split viewer into parts`   |
| `test`     | tests                            | `test: add upload form tests`         |
| `chore`    | setup, config, dependencies      | `chore: add husky and commitlint`     |

### Automatic checks

- **On every commit (Husky):** ESLint and Prettier check the frontend, and commitlint checks the commit message. If something fails, the commit is stopped. Fix formatting with `npm run format`.
- **On every pull request and push to `dev`/`main` (GitHub Actions):** the frontend gets the same lint and format checks plus a production build; the backend gets `ruff check`, `ruff format --check` and `pytest`.
