from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from firebase_admin import firestore
from pydantic import BaseModel, Field

from app.core.auth import CurrentUser, require_student
from app.core.firebase import get_firestore

router = APIRouter()


class CommunityPostCreate(BaseModel):
    type: Literal["post", "discussion", "announcement"] = "post"
    title: str = Field(..., min_length=1, max_length=140)
    content: str = Field(..., min_length=1, max_length=3000)


class CommunityCommentCreate(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)


def _is_community_admin(uid: str) -> bool:
    snap = get_firestore().collection("users").document(uid).get()
    return bool(snap.exists and (snap.to_dict() or {}).get("communityAdmin") is True)


def _post_view(snap, user: CurrentUser, is_admin: bool = False) -> dict:
    data = snap.to_dict() or {}
    return {
        "id": snap.id,
        "type": data.get("type", "post"),
        "title": data.get("title", ""),
        "content": data.get("content", ""),
        "authorId": data.get("ownerId", ""),
        "authorName": data.get("authorName", ""),
        "createdAtIso": data.get("createdAtIso", ""),
        "updatedAtIso": data.get("updatedAtIso", ""),
        "commentCount": int(data.get("commentCount", 0) or 0),
        "canDelete": data.get("ownerId") == user.uid or is_admin,
    }


def _comment_view(snap, user: CurrentUser, is_admin: bool = False) -> dict:
    data = snap.to_dict() or {}
    return {
        "id": snap.id,
        "postId": data.get("postId", ""),
        "authorId": data.get("ownerId", ""),
        "authorName": data.get("authorName", ""),
        "text": data.get("text", ""),
        "createdAtIso": data.get("createdAtIso", ""),
        "canDelete": data.get("ownerId") == user.uid or is_admin,
    }


@router.get("/status")
def community_status(
    user: CurrentUser = Depends(require_student),
):
    return {"isCommunityAdmin": _is_community_admin(user.uid)}


@router.get("/posts")
def list_posts(
    limit: int = Query(default=50, ge=1, le=100),
    user: CurrentUser = Depends(require_student),
):
    rows = (
        get_firestore()
        .collection("community_posts")
        .order_by("createdAtIso", direction=firestore.Query.DESCENDING)
        .limit(limit)
        .stream()
    )
    is_admin = _is_community_admin(user.uid)
    return {"posts": [_post_view(row, user, is_admin) for row in rows]}


@router.post("/posts")
def create_post(
    body: CommunityPostCreate,
    user: CurrentUser = Depends(require_student),
):
    if body.type == "announcement" and not _is_community_admin(user.uid):
        raise HTTPException(status_code=403, detail="Community admin required for announcements")

    title = body.title.strip()
    content = body.content.strip()
    if not title or not content:
        raise HTTPException(status_code=400, detail="Title and content are required")

    now = datetime.now(timezone.utc).isoformat()
    ref = get_firestore().collection("community_posts").document()
    ref.set(
        {
            "ownerId": user.uid,
            "authorName": user.display_name or "Student",
            "type": body.type,
            "title": title,
            "content": content,
            "commentCount": 0,
            "createdAt": firestore.SERVER_TIMESTAMP,
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "createdAtIso": now,
            "updatedAtIso": now,
        }
    )
    return {"id": ref.id, "created": True}


@router.delete("/posts/{post_id}")
def delete_post(
    post_id: str,
    user: CurrentUser = Depends(require_student),
):
    db = get_firestore()
    ref = db.collection("community_posts").document(post_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Post not found")
    data = snap.to_dict() or {}
    if data.get("ownerId") != user.uid and not _is_community_admin(user.uid):
        raise HTTPException(status_code=403, detail="Only the author can delete this post")

    for comment in db.collection("community_comments").where("postId", "==", post_id).stream():
        comment.reference.delete()
    ref.delete()
    return {"deleted": True}


@router.get("/posts/{post_id}/comments")
def list_comments(
    post_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    user: CurrentUser = Depends(require_student),
):
    db = get_firestore()
    post = db.collection("community_posts").document(post_id).get()
    if not post.exists:
        raise HTTPException(status_code=404, detail="Post not found")

    comments = list(
        db.collection("community_comments")
        .where("postId", "==", post_id)
        .limit(limit)
        .stream()
    )
    comments.sort(
        key=lambda item: str((item.to_dict() or {}).get("createdAtIso") or "")
    )
    is_admin = _is_community_admin(user.uid)
    return {"comments": [_comment_view(row, user, is_admin) for row in comments]}


@router.post("/posts/{post_id}/comments")
def create_comment(
    post_id: str,
    body: CommunityCommentCreate,
    user: CurrentUser = Depends(require_student),
):
    db = get_firestore()
    post_ref = db.collection("community_posts").document(post_id)
    post = post_ref.get()
    if not post.exists:
        raise HTTPException(status_code=404, detail="Post not found")

    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Comment is empty")

    now = datetime.now(timezone.utc).isoformat()
    ref = db.collection("community_comments").document()
    ref.set(
        {
            "postId": post_id,
            "ownerId": user.uid,
            "authorName": user.display_name or "Student",
            "text": text,
            "createdAt": firestore.SERVER_TIMESTAMP,
            "createdAtIso": now,
        }
    )
    post_ref.update(
        {
            "commentCount": firestore.Increment(1),
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "updatedAtIso": now,
        }
    )
    return {"id": ref.id, "created": True}


@router.delete("/posts/{post_id}/comments/{comment_id}")
def delete_comment(
    post_id: str,
    comment_id: str,
    user: CurrentUser = Depends(require_student),
):
    db = get_firestore()
    post_ref = db.collection("community_posts").document(post_id)
    post = post_ref.get()
    if not post.exists:
        raise HTTPException(status_code=404, detail="Post not found")

    ref = db.collection("community_comments").document(comment_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Comment not found")
    data = snap.to_dict() or {}
    if data.get("postId") != post_id:
        raise HTTPException(status_code=404, detail="Comment not found")
    if data.get("ownerId") != user.uid and not _is_community_admin(user.uid):
        raise HTTPException(status_code=403, detail="Only the author can delete this comment")

    ref.delete()
    post_ref.update(
        {
            "commentCount": firestore.Increment(-1),
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "updatedAtIso": datetime.now(timezone.utc).isoformat(),
        }
    )
    return {"deleted": True}
