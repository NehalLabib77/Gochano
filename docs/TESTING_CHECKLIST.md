# Gochano — Testing Checklist

## Backend

```bash
cd backend
pytest -q
```

The updated source passed **67 backend tests** in the implementation workspace.

## Flutter

```bash
cd flutter_app
flutter clean
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

> Flutter/Dart SDK is not installed in this workspace. Run the commands above locally before release.

## Live integration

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
