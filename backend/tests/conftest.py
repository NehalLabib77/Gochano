"""
Shared test harness for Gochano backend tests.

These tests run against the real FastAPI app via ``TestClient``, but every
external dependency (Firebase Admin, Firebase object storage, Tesseract OCR,
pdf2image/Pillow) is replaced with an in-memory fake so the tests are
deterministic, hermetic, and free of network calls.

The conftest installs lightweight stand-in modules on ``sys.modules`` **before**
``app.main`` is imported, so the real optional dependencies never need to be
installed in the test environment.
"""

from __future__ import annotations

import sys
import types
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Stub optional third-party modules so app.* imports succeed in any env.
# ---------------------------------------------------------------------------

def _install_stub(
    name: str, *, attrs: dict[str, Any] | None = None, members: list[str] | None = None
) -> None:
    """Insert or augment a module entry on ``sys.modules`` without losing
    attributes the caller set directly beforehand (e.g. ``__path__``)."""
    module = sys.modules.get(name) or types.ModuleType(name)
    for attr, value in (attrs or {}).items():
        setattr(module, attr, value)
    for member in members or []:
        if not hasattr(module, member):
            setattr(module, member, lambda *a, **k: None)
    sys.modules[name] = module


# Firebase Admin — import-time stand-ins; fixtures patch runtime behaviour.
_firebase_admin = types.ModuleType("firebase_admin")
_firebase_admin.__path__ = []
_firebase_admin._apps = []
_firebase_admin.initialize_app = lambda *a, **k: object()

_firebase_auth = types.ModuleType("firebase_admin.auth")
_firebase_auth.verify_id_token = lambda *a, **k: {}
_firebase_auth.delete_user = lambda *a, **k: None

_firebase_credentials = types.ModuleType("firebase_admin.credentials")
_firebase_credentials.Certificate = lambda info: info

_firebase_firestore = types.ModuleType("firebase_admin.firestore")
_firebase_firestore.client = lambda: None
_firebase_firestore.SERVER_TIMESTAMP = object()
_firebase_firestore.ServerTimestamp = object
_firebase_firestore.ArrayUnion = lambda values: values
_firebase_firestore.Increment = lambda value: value
_firebase_firestore.transactional = lambda func: func
_firebase_firestore.Query = types.SimpleNamespace(DESCENDING="DESCENDING", ASCENDING="ASCENDING")

_firebase_admin.auth = _firebase_auth
_firebase_admin.credentials = _firebase_credentials
_firebase_admin.firestore = _firebase_firestore

# Firebase Storage — stubbed at import time so storage_service.py can be
# imported in tests. The bucket/Client surface is only used inside the
# production code path, so a minimal namespace is enough.
_firebase_storage = types.ModuleType("firebase_admin.storage")
_firebase_storage.Client = lambda *a, **k: types.SimpleNamespace(
    bucket=lambda name: types.SimpleNamespace(
        blob=lambda path: types.SimpleNamespace(
            upload_from_string=lambda *a, **k: None,
            generate_signed_url=lambda **k: "http://fake/signed",
            download_as_bytes=lambda: b"%PDF-1.4\n%fake",
            delete=lambda: None,
        )
    )
)
_firebase_admin.storage = _firebase_storage

sys.modules["firebase_admin"] = _firebase_admin
sys.modules["firebase_admin.auth"] = _firebase_auth
sys.modules["firebase_admin.credentials"] = _firebase_credentials
sys.modules["firebase_admin.firestore"] = _firebase_firestore
sys.modules["firebase_admin.storage"] = _firebase_storage


# OCR / image helpers — only used by prescription upload route. We patch the
# service functions to deterministic no-ops in the route-level tests; the
# import-only stubs are enough for app.main to load.
_install_stub("pytesseract")
_install_stub(
    "pdf2image",
    attrs={"convert_from_bytes": lambda *a, **k: []},
)

# PIL — provide the attributes pypdf probes at import time
_pil_pkg = types.ModuleType("PIL")
_pil_pkg.__path__ = []  # mark as package so PIL.Image can live under it
_pil_pkg.__version__ = "0.0-fake"
_pil_pkg.isImageFile = lambda *a, **k: False
sys.modules["PIL"] = _pil_pkg
_pil_image = types.ModuleType("PIL.Image")
_pil_image.__version__ = "0.0-fake"
_pil_image.open = lambda *a, **k: None
_pil_image.new = lambda *a, **k: None
sys.modules["PIL.Image"] = _pil_image
_pil_pkg.Image = _pil_image

_pil_enhance = types.ModuleType("PIL.ImageEnhance")
_pil_enhance.Contrast = lambda image: types.SimpleNamespace(enhance=lambda factor: image)
sys.modules["PIL.ImageEnhance"] = _pil_enhance
_pil_pkg.ImageEnhance = _pil_enhance

_pil_filter = types.ModuleType("PIL.ImageFilter")
_pil_filter.SHARPEN = object()
sys.modules["PIL.ImageFilter"] = _pil_filter
_pil_pkg.ImageFilter = _pil_filter

_pil_ops = types.ModuleType("PIL.ImageOps")
_pil_ops.exif_transpose = lambda image: image
_pil_ops.grayscale = lambda image: image
_pil_ops.autocontrast = lambda image, cutoff=0: image
sys.modules["PIL.ImageOps"] = _pil_ops
_pil_pkg.ImageOps = _pil_ops


# ---------------------------------------------------------------------------
# In-memory fakes for Firebase Admin + Firebase Auth.
# ---------------------------------------------------------------------------


class _FakeQuery:
    def __init__(self, docs: list, field: str | None = None, op: str | None = None, value: Any = None):
        self._docs = docs
        self._field = field
        self._op = op
        self._value = value

    def where(self, field: str, op: str, value: Any = None):
        matched = []
        for doc in self._docs:
            data = doc["data"] or {}
            if op == "array_contains":
                if value in (data.get(field) or []):
                    matched.append(doc)
            elif op == "==":
                if data.get(field) == value:
                    matched.append(doc)
            else:
                matched.append(doc)
        return _FakeQuery(matched, field, op, value)

    def limit(self, n: int):
        return _FakeQuery(self._docs[:n])

    def order_by(self, field: str, direction=None):
        # direction is ignored — DESCENDING is just reverse-sort on field.
        sorted_docs = sorted(
            self._docs,
            key=lambda d: (d.get("data") or {}).get(field) or "",
            reverse=True,
        )
        return _FakeQuery(sorted_docs)

    def stream(self):
        for doc in self._docs:
            data = doc["data"] or {}
            if self._op == "==" and self._field is not None:
                if data.get(self._field) != self._value:
                    continue
            if self._op == "array_contains" and self._field is not None:
                if self._value not in (data.get(self._field) or []):
                    continue
            yield doc["snap"]

    def get(self, transaction=None):  # pragma: no cover - transactional path
        return self._docs[0]["snap"] if self._docs else _NoSnap()


class _FakeCollectionGroup(_FakeQuery):
    def __init__(self, group_id: str, db: "FakeFirestore"):
        docs = []
        for bucket_name, bucket in db._collections.items():
            if bucket_name == group_id:
                continue  # collection-group only
            for d in bucket.values():
                # treat any nested key with this id as a hit
                docs.append(d)
        super().__init__(docs)


class _Snap:
    def __init__(self, ref: "_FakeDocRef", data: dict | None):
        self.reference = ref
        self.id = ref.id
        self._data = data or {}

    @property
    def exists(self) -> bool:
        return bool(self._data)

    def to_dict(self) -> dict:
        return dict(self._data)


class _NoSnap(_Snap):
    def __init__(self):
        super().__init__(_FakeDocRef(None, "", {}), {})
        self.exists = False


class _FakeDocRef:
    def __init__(self, db: "FakeFirestore | None", collection: str, doc_id: str, parent_collection: str = ""):
        self._db = db
        self._collection = collection
        self.id = doc_id

    def get(self, transaction=None):
        bucket = self._db._collections.setdefault(self._collection, {}) if self._db else {}
        data = bucket.get(self.id, {})
        return _Snap(self, data)

    def set(self, data: dict, merge: bool = False):
        bucket = self._db._collections.setdefault(self._collection, {})
        if merge and self.id in bucket:
            merged = {**bucket[self.id], **data}
            bucket[self.id] = merged
        else:
            bucket[self.id] = dict(data)
        self._db._record("set", self._collection, self.id)

    def update(self, data: dict):
        bucket = self._db._collections.setdefault(self._collection, {})
        bucket[self.id] = {**bucket.get(self.id, {}), **data}
        self._db._record("update", self._collection, self.id)

    def delete(self):
        bucket = self._db._collections.setdefault(self._collection, {})
        bucket.pop(self.id, None)
        # also drop any subcollections created during this doc's lifetime
        for sub in [k for k in self._db._collections if k.startswith(f"{self._collection}/{self.id}/")]:
            self._db._collections.pop(sub, None)
        self._db._record("delete", self._collection, self.id)

    def collections(self):
        prefix = f"{self._collection}/{self.id}/"
        sub_ids = sorted({k[len(prefix):].split("/", 1)[0] for k in self._db._collections if k.startswith(prefix)})
        for sub_id in sub_ids:
            yield _FakeDocRef(self._db, f"{prefix}{sub_id}", "_", parent_collection=self._collection)

    def collection(self, sub_id: str) -> "_FakeCollection":
        return _FakeCollection(self._db, self, sub_id)


class _FakeCollection:
    def __init__(self, db: "FakeFirestore", parent_ref: "_FakeDocRef | None", name: str):
        if parent_ref is None:
            self._path = name
            self._db = db
        else:
            self._path = f"{parent_ref._collection}/{parent_ref.id}/{name}"
            self._db = db

    def document(self, doc_id: str | None = None) -> _FakeDocRef:
        if doc_id is None:
            from uuid import uuid4

            doc_id = uuid4().hex
        return _FakeDocRef(self._db, self._path, doc_id)

    def add(self, data: dict) -> tuple[_FakeDocRef, datetime]:
        from uuid import uuid4

        doc_id = uuid4().hex
        ref = _FakeDocRef(self._db, self._path, doc_id)
        ref.set(data)
        return ref, datetime.now(timezone.utc)

    def where(self, field: str, op: str = "==", value: Any = None):
        bucket = self._db._collections.setdefault(self._path, {})
        matched = []
        for k, v in bucket.items():
            if op == "==":
                if v.get(field) != value:
                    continue
            elif op == "array_contains":
                if value not in (v.get(field) or []):
                    continue
            matched.append({"snap": _Snap(_FakeDocRef(self._db, self._path, k), v), "data": v})
        return _FakeQuery(matched, field, op, value)

    def stream(self):
        bucket = self._db._collections.setdefault(self._path, {})
        for k, v in bucket.items():
            yield _Snap(_FakeDocRef(self._db, self._path, k), v)

    def order_by(self, field: str, direction=None):
        bucket = self._db._collections.setdefault(self._path, {})
        sorted_items = sorted(
            bucket.items(),
            key=lambda kv: (kv[1].get(field) or ""),
            reverse=True,
        )
        new_q = _FakeQuery([
            {"snap": _Snap(_FakeDocRef(self._db, self._path, k), v), "data": v}
            for k, v in sorted_items
        ])
        return new_q

    def limit(self, n: int):
        bucket = self._db._collections.setdefault(self._path, {})
        items = list(bucket.items())[:n]
        return _FakeQuery([
            {"snap": _Snap(_FakeDocRef(self._db, self._path, k), v), "data": v}
            for k, v in items
        ])


class FakeFirestore:
    """Minimal Firestore stand-in covering the operations Gochano uses."""

    def __init__(self):
        self._collections: dict[str, dict[str, dict]] = {}
        self.events: list[tuple[str, str, str]] = []

    def _record(self, op: str, collection: str, doc_id: str) -> None:
        self.events.append((op, collection, doc_id))

    def collection(self, name: str) -> _FakeCollection:
        return _FakeCollection(self, None, name)

    def collection_group(self, name: str) -> _FakeCollectionGroup:
        return _FakeCollectionGroup(name, self)

    def transaction(self) -> "FakeTransaction":
        return FakeTransaction(self)

    # Convenience used by tests
    def seed(self, collection: str, doc_id: str, data: dict) -> None:
        self._collections.setdefault(collection, {})[doc_id] = dict(data)


class FakeTransaction:
    def __init__(self, db: FakeFirestore):
        self.db = db

    @staticmethod
    def transactional(func: Callable) -> Callable:
        return func


class FakeAuth:
    """Records delete_user calls; ID-token verification is set per-test."""

    def __init__(self):
        self.deleted: list[str] = []
        self.tokens: dict[str, dict] = {}

    def issue(self, uid: str, *, email: str = "u@example.com", verified: bool = True, email_field: str = "email") -> str:
        token = f"token-{uid}"
        self.tokens[token] = {"uid": uid, "email": email, "email_verified": verified}
        return token

    def verify_id_token(self, token: str, check_revoked: bool = True) -> dict:
        if token not in self.tokens:
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="invalid token")
        return dict(self.tokens[token])

    def delete_user(self, uid: str) -> None:
        self.deleted.append(uid)


class FakeObjectStorage:
    def __init__(self):
        self.uploads: list[tuple[str, int, str]] = []  # (path, size, content_type)
        self.deletes: list[str] = []

    def upload_bytes(self, path: str, data: bytes, content_type: str) -> None:
        self.uploads.append((path, len(data), content_type))

    def create_signed_url(self, path: str, ttl: int = 60, download: bool = False) -> str:
        return f"http://fake/{path}?ttl={ttl}&download={int(bool(download))}"

    def download_bytes(self, path: str) -> bytes:
        return b"%PDF-1.4\n%fake"

    def delete_file(self, path: str) -> None:
        self.deletes.append(path)


# ---------------------------------------------------------------------------
# Pytest fixtures.
# ---------------------------------------------------------------------------


@pytest.fixture()
def fake_db() -> FakeFirestore:
    return FakeFirestore()


@pytest.fixture()
def fake_auth() -> FakeAuth:
    return FakeAuth()


@pytest.fixture()
def fake_storage() -> FakeObjectStorage:
    return FakeObjectStorage()


@pytest.fixture()
def client(monkeypatch, fake_db, fake_auth, fake_storage, request):
    """
    Replace every external collaborator with fakes, then return a TestClient.
    Tests request this fixture (or override ``request.param`` for custom auth)
    and pass Firebase ID tokens via ``Authorization: Bearer <token>``.
    """
    # --- Firebase ---
    import app.core.firebase as fb_mod
    import app.core.auth as auth_mod
    from app.routers import account as account_router_mod

    monkeypatch.setattr(fb_mod, "_ensure_firebase", lambda: None)
    monkeypatch.setattr(fb_mod, "get_firestore", lambda: fake_db)

    # auth.py imports these names into its own module namespace via
    # ``from app.core.firebase import ...``, so we must patch both the
    # source module *and* the already-bound names inside auth.py.
    monkeypatch.setattr(auth_mod, "_ensure_firebase", lambda: None)
    monkeypatch.setattr(auth_mod, "get_firestore", lambda: fake_db)

    monkeypatch.setattr(auth_mod.auth, "verify_id_token", fake_auth.verify_id_token)
    monkeypatch.setattr(auth_mod.auth, "delete_user", fake_auth.delete_user)

    # The account router imports ``from firebase_admin import auth`` directly,
    # so it has its own bound reference to the firebase_admin.auth module.
    monkeypatch.setattr(account_router_mod.auth, "delete_user", fake_auth.delete_user)

    # --- Storage ---
    import app.services.storage_service as st_mod

    monkeypatch.setattr(st_mod, "upload_bytes", fake_storage.upload_bytes)
    monkeypatch.setattr(st_mod, "create_signed_url", fake_storage.create_signed_url)
    monkeypatch.setattr(st_mod, "download_bytes", fake_storage.download_bytes)
    monkeypatch.setattr(st_mod, "delete_file", fake_storage.delete_file)

    # Routers that did ``from app.services.storage_service import delete_file``
    # or ``create_signed_url`` or ``download_bytes`` have their own module-bound
    # copies that must also be patched.
    import app.routers.account as _acc_router_mod
    import app.routers.materials as _mat_router_mod
    import app.routers.ai as _ai_router_mod
    for _mod in (_acc_router_mod, _mat_router_mod, _ai_router_mod):
        for _name, _fake in (
            ("delete_file", fake_storage.delete_file),
            ("create_signed_url", fake_storage.create_signed_url),
            ("download_bytes", fake_storage.download_bytes),
            ("upload_bytes", fake_storage.upload_bytes),
        ):
            if hasattr(_mod, _name):
                monkeypatch.setattr(_mod, _name, _fake)

    # --- OCR (used by /api/prescriptions/extract) ---
    import app.services.ocr_service as ocr_mod

    monkeypatch.setattr(
        ocr_mod,
        "extract_text",
        lambda data, content_type: f"fake-text-bytes={len(data)}",
    )
    monkeypatch.setattr(
        ocr_mod,
        "candidate_lines",
        lambda text: ["Paracetamol 500mg", "1+0+1 after meal"],
    )

    # --- AI service: deterministic, no quota side-effects unless we want ---
    import app.services.ai_service as ai_mod

    async def _fake_generate(uid: str, prompt: str) -> str:
        return f"echo({len(prompt)})"

    monkeypatch.setattr(ai_mod, "generate", _fake_generate)
    # The AI router bound ``generate`` at import time, so patch that too.
    import app.routers.ai as _ai_router_mod
    if hasattr(_ai_router_mod, "generate"):
        monkeypatch.setattr(_ai_router_mod, "generate", _fake_generate)

    # Avoid Gemini quota document mutations from polluting the fake db.
    monkeypatch.setattr(ai_mod, "_consume_quota", lambda uid: None)
    from app.routers import materials as mat_router_mod
    from app.routers import account as account_router_mod
    from app.routers import groups as groups_router_mod
    from app.routers import part3 as part3_router_mod
    from app.routers import community as community_router_mod

    monkeypatch.setattr(mat_router_mod, "_consume_upload_quota", lambda uid: None)

    # Routers that call ``from app.core.firebase import _ensure_firebase,
    # get_firestore`` need their own module-bound copies patched too — the
    # `from X import Y` form captures the name at import time.
    for _r_mod in (account_router_mod, groups_router_mod, mat_router_mod, part3_router_mod, community_router_mod):
        if hasattr(_r_mod, "_ensure_firebase"):
            monkeypatch.setattr(_r_mod, "_ensure_firebase", lambda: None)
        if hasattr(_r_mod, "get_firestore"):
            monkeypatch.setattr(_r_mod, "get_firestore", lambda: fake_db)

    # Service modules also bind `get_firestore` at import time.
    import app.services.permission_service as perm_mod
    if hasattr(perm_mod, "get_firestore"):
        monkeypatch.setattr(perm_mod, "get_firestore", lambda: fake_db)

    # Settings: zero out limits we want to assert against during tests.
    from app.core.config import get_settings

    get_settings.cache_clear()

    # Import app.main AFTER all patches are in place.
    from app.main import app as fastapi_app

    with TestClient(fastapi_app) as c:
        yield c

    get_settings.cache_clear()


# Helpers used across tests --------------------------------------------------


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def seed_profile(db: FakeFirestore, uid: str, *, role: str = "student", name: str = "Test") -> None:
    db.seed(
        "users",
        uid,
        {
            "displayName": name,
            "email": f"{uid}@example.com",
            "role": role,
            "university": "Test University",
            "department": "CSE",
            "semester": "5",
        },
    )
