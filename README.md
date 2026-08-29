# Gochano

**One Place for Everything** — a Flutter + FastAPI student-life application combining study, productivity, expense management, daily-life tools, and student community features.

## Repository Layout

```
Gochano/
├── flutter_app/    # Flutter client (android/, lib/, assets/, pubspec.yaml)
├── backend/        # FastAPI service (app/, alembic/, tests/, data/)
├── database/       # PostgreSQL schema + migrations + seeds
├── firebase/       # firestore.rules, storage.rules, firebase.json
├── docs/           # Implementation, audit, API, deployment docs
└── README.md
```

## Final Architecture

```text
Flutter (flutter_app/)
        |
FastAPI (backend/ — Render)
  +-- Firebase Authentication
  +-- Firestore (app/user feature data)
  +-- Firebase Storage (PDF/image/document files)
  +-- PostgreSQL / SQLAlchemy (CommuteBD structured transport dataset)
  +-- Gemini AI
  +-- OSRM / Nominatim
```

There is **no active Supabase runtime dependency**.

## Feature Status

| Tier | Feature | Status |
|---|---|:---:|
| 1 | Study Workspace | ✅ |
| 1 | Notes + PDF Manager | ✅ |
| 1 | Task Manager | ✅ |
| 1 | AI Assistant | ✅ |
| 1 | Expense Tracker | ✅ |
| 2 | Grocery / Bazar | ✅ |
| 2 | Transport Helper / CommuteBD | ✅ |
| 2 | Medicine Reminder | ✅ |
| 3 | Note Sharing / Study Groups | ✅ |
| 3 | Campus Community | ✅ |

See `docs/GOCHANO_FINAL_IMPLEMENTATION_REPORT.md` for the full audit, change list, and release checklist.

## Run — Flutter (local)

```bash
cd flutter_app
flutter clean
flutter pub get
flutter analyze
flutter run --dart-define=API_BASE_URL=https://YOUR-RENDER-SERVICE.onrender.com
```

## Run — Backend (local)

```bash
cd backend
python -m venv .venv
# activate the virtual environment
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Keep real credentials out of source control — use `backend/.env.example` as a template and store production secrets only in Render / Firebase configuration.

## Run — Backend tests

```bash
cd backend
pytest -q
```

## Release Checklist

Before production submission, verify on a real device/backend:

- Firebase login + verified student account
- Semester / subject / resource CRUD
- PDF upload / open / download / edit / replace / version increment
- Task add / edit / complete / delete / reminder
- AI normal question + PDF question + image question
- Expense daily entry + Grocery/Bazar purchase + budget + analytics
- Medicine manual entry + reminder + OCR confirmation
- CommuteBD search / route / fare report against live PostgreSQL
- Group Shared Box owner / member permissions
- Campus Community post / discussion / comment / admin announcement
- English / Bangla selected-language consistency
- Dark mode on all updated screens
