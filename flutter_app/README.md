# Gochano

**One Place for Everything** — a Flutter + FastAPI student-life application combining study, productivity, expense management, daily-life tools and student community features.

## Final Feature Structure

### Tier 1 — Must Have
- Study Workspace
- Notes + PDF Manager
- Task Manager
- AI Assistant
- Expense Tracker

### Tier 2 — Very Useful
- Grocery/Bazar Manager (inside Expense)
- CommuteBD Transport Helper
- Medicine Reminder

### Tier 3 — Community
- Note Sharing / Study Groups
- Campus Community

## Architecture

```text
Flutter
  |
FastAPI (Render)
  +-- Firebase Authentication
  +-- Firestore
  +-- Firebase Storage
  +-- PostgreSQL / SQLAlchemy (CommuteBD data)
  +-- Gemini AI
  +-- OSRM / Nominatim
```

There is no active Supabase runtime dependency.

## Expense

There is one user-facing module named **Expense**. It contains daily expense entry, Grocery/Bazar, budget, calendar and analytics. Grocery/Bazar has no OCR feature.

## Local Flutter Run

```bash
flutter clean
flutter pub get
flutter analyze
flutter run --dart-define=API_BASE_URL=https://YOUR-RENDER-SERVICE.onrender.com
```

## Backend Run

Create a local `.env` from `.env.example` and keep all real credentials out of source control.

```bash
cd backend
python -m venv .venv
# activate the virtual environment
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Backend Test

```bash
pytest -q
```

The updated source passed **67 backend tests** in the implementation workspace.

See `GOCHANO_FINAL_IMPLEMENTATION_REPORT.md` for the detailed audit, changes and release checklist.
