"""Shared database helpers used by both web routes and API blueprint."""

import sqlite3

from flask import abort

from config import DATABASE

# Valid sort expressions mapped from user-facing parameter values
SORT_MAP = {
    "created_desc": "created DESC",
    "created_asc": "created ASC",
    "title_asc": "title ASC",
    "title_desc": "title DESC",
}


def get_db_connection():
    """Open and return a SQLite connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def get_post(post_id):
    """Fetch a single post by id; abort with 404 if not found.

    Args:
        post_id: Integer primary key of the post.

    Returns:
        sqlite3.Row representing the post.
    """
    conn = get_db_connection()
    post = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    conn.close()
    if post is None:
        abort(404)
    return post


def get_published_posts(page=1, per_page=5, search="", sort="created_desc"):
    """Return a page of published posts filtered by search query.

    Args:
        page: 1-based page number.
        per_page: Number of posts per page.
        search: Optional search string matched against title and content.
        sort: Sort key — one of 'created_desc', 'created_asc', 'title_asc', 'title_desc'.

    Returns:
        Tuple of (list[sqlite3.Row], total_count).
    """
    order = SORT_MAP.get(sort, "created DESC")
    like = f"%{search}%"
    offset = (page - 1) * per_page

    conn = get_db_connection()
    total = conn.execute(
        "SELECT COUNT(*) FROM posts WHERE published = 1 AND (title LIKE ? OR content LIKE ?)",
        (like, like),
    ).fetchone()[0]
    posts = conn.execute(
        f"SELECT * FROM posts WHERE published = 1 AND (title LIKE ? OR content LIKE ?)"
        f" ORDER BY {order} LIMIT ? OFFSET ?",
        (like, like, per_page, offset),
    ).fetchall()
    conn.close()
    return posts, total


def get_all_posts():
    """Return all posts (including drafts) ordered by newest first.

    Used for RSS feed, sitemap, CSV export, and statistics.

    Returns:
        List of sqlite3.Row objects.
    """
    conn = get_db_connection()
    posts = conn.execute("SELECT * FROM posts ORDER BY created DESC").fetchall()
    conn.close()
    return posts


def get_stats():
    """Return blog statistics as a dict.

    Returns:
        Dict with keys: total, published, drafts, newest, oldest.
    """
    conn = get_db_connection()
    row = conn.execute(
        "SELECT COUNT(*) AS total, SUM(published) AS pub,"
        " MIN(created) AS oldest, MAX(created) AS newest FROM posts"
    ).fetchone()
    conn.close()
    total = row["total"] or 0
    pub = int(row["pub"] or 0)
    return {
        "total": total,
        "published": pub,
        "drafts": total - pub,
        "newest": row["newest"],
        "oldest": row["oldest"],
    }
