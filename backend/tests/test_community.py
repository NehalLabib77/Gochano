"""Campus Community API contract tests."""

import sys
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))


def _h(fake_auth, uid):
    return {"Authorization": f"Bearer {fake_auth.issue(uid)}"}


def _student(fake_db, uid, name="Student", **extra):
    fake_db.seed(
        "users",
        uid,
        {"role": "student", "displayName": name, **extra},
    )


def test_student_can_create_and_list_community_post(client, fake_db, fake_auth):
    uid = "community-u1"
    _student(fake_db, uid, "Amina")

    created = client.post(
        "/api/community/posts",
        headers=_h(fake_auth, uid),
        json={
            "type": "discussion",
            "title": "Database study session",
            "content": "Anyone joining the DBMS revision session?",
        },
    )
    assert created.status_code == 200, created.text
    post_id = created.json()["id"]

    listed = client.get(
        "/api/community/posts",
        headers=_h(fake_auth, uid),
    )
    assert listed.status_code == 200, listed.text
    posts = listed.json()["posts"]
    assert any(p["id"] == post_id for p in posts)
    post = next(p for p in posts if p["id"] == post_id)
    assert post["type"] == "discussion"
    assert post["authorName"] == "Amina"
    assert post["canDelete"] is True


def test_normal_student_cannot_create_announcement(client, fake_db, fake_auth):
    uid = "community-u2"
    _student(fake_db, uid)
    resp = client.post(
        "/api/community/posts",
        headers=_h(fake_auth, uid),
        json={"type": "announcement", "title": "Notice", "content": "Class moved."},
    )
    assert resp.status_code == 403, resp.text


def test_community_admin_can_create_announcement(client, fake_db, fake_auth):
    uid = "community-admin"
    _student(fake_db, uid, "Admin", communityAdmin=True)
    resp = client.post(
        "/api/community/posts",
        headers=_h(fake_auth, uid),
        json={"type": "announcement", "title": "Campus Notice", "content": "Library closes at 8 PM."},
    )
    assert resp.status_code == 200, resp.text


def test_student_can_comment_on_post(client, fake_db, fake_auth):
    author = "community-author"
    commenter = "community-commenter"
    _student(fake_db, author, "Author")
    _student(fake_db, commenter, "Commenter")

    post = client.post(
        "/api/community/posts",
        headers=_h(fake_auth, author),
        json={"type": "post", "title": "Study room", "content": "Room 201 is free."},
    )
    post_id = post.json()["id"]

    comment = client.post(
        f"/api/community/posts/{post_id}/comments",
        headers=_h(fake_auth, commenter),
        json={"text": "Thanks for sharing."},
    )
    assert comment.status_code == 200, comment.text

    listed = client.get(
        f"/api/community/posts/{post_id}/comments",
        headers=_h(fake_auth, commenter),
    )
    assert listed.status_code == 200, listed.text
    comments = listed.json()["comments"]
    assert len(comments) == 1
    assert comments[0]["text"] == "Thanks for sharing."
    assert comments[0]["canDelete"] is True


def test_only_author_or_admin_can_delete_post(client, fake_db, fake_auth):
    author = "community-delete-owner"
    outsider = "community-delete-outsider"
    _student(fake_db, author)
    _student(fake_db, outsider)

    post = client.post(
        "/api/community/posts",
        headers=_h(fake_auth, author),
        json={"type": "post", "title": "Keep", "content": "Owner content"},
    )
    post_id = post.json()["id"]

    blocked = client.delete(
        f"/api/community/posts/{post_id}",
        headers=_h(fake_auth, outsider),
    )
    assert blocked.status_code == 403, blocked.text

    deleted = client.delete(
        f"/api/community/posts/{post_id}",
        headers=_h(fake_auth, author),
    )
    assert deleted.status_code == 200, deleted.text
    assert post_id not in fake_db._collections.get("community_posts", {})


def test_community_status_reports_admin_flag(client, fake_db, fake_auth):
    student = "community-status-student"
    admin = "community-status-admin"
    _student(fake_db, student)
    _student(fake_db, admin, communityAdmin=True)

    student_resp = client.get("/api/community/status", headers=_h(fake_auth, student))
    admin_resp = client.get("/api/community/status", headers=_h(fake_auth, admin))

    assert student_resp.status_code == 200, student_resp.text
    assert admin_resp.status_code == 200, admin_resp.text
    assert student_resp.json()["isCommunityAdmin"] is False
    assert admin_resp.json()["isCommunityAdmin"] is True
