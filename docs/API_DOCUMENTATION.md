# Gochano — API Documentation (placeholder)

The FastAPI service in `backend/` exposes the following routers:

- `auth`, `me`, `account` — Firebase-authenticated identity & account export / deletion
- `study`, `materials`, `tasks` — Study Workspace, Notes/PDF Manager, Task Manager
- `ai` — Gemini general, PDF-question, image-question endpoints
- `medicine`, `prescriptions` — manual entries + prescription OCR
- `commute`, `reports` — CommuteBD search, routing, fare engine, fare reports
- `groups` — private study groups + Shared Box resources
- `community` — Campus Community posts, discussions, comments, announcements
- `health` — service liveness probe

See the live OpenAPI schema at `${API_BASE_URL}/docs` once the backend is deployed.
