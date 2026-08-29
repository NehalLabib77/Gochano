# Gochano — Deployment Guide (placeholder)

## Backend (Render)

1. Create a new Render Web Service pointing at `backend/`.
2. Use `backend/Dockerfile` as the build path.
3. Provide environment variables from `backend/.env.example` via Render secrets.
4. Attach the PostgreSQL instance used for CommuteBD data.

## Database (PostgreSQL)

1. Apply migrations from `database/alembic/` (or `backend/alembic/`).
2. Seed CommuteBD core data using `backend/scripts/seed_commutebd_postgres.py`.

## Firebase

1. Update `firebase/firestore.rules` and `firebase/storage.rules` with per-collection policies.
2. Place `google-services.json` under `flutter_app/android/app/` (gitignored).

## Flutter

1. `cd flutter_app`
2. `flutter pub get`
3. Build with `flutter build apk --release` (or `appbundle`).
