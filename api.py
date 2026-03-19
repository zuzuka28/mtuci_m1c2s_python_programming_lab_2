"""REST API blueprint for the blog application.

All routes are mounted under the /api prefix registered in main.py.
Authentication is required via the X-API-Key header for every request.

Endpoints:
    GET    /api/posts           List posts with pagination, filtering, sorting
    GET    /api/posts/<id>      Get a single post
    POST   /api/posts           Create a post
    PUT    /api/posts/<id>      Update a post
    DELETE /api/posts/<id>      Delete a post
"""

import math

from flask import Blueprint, jsonify, request

import config
from database import get_db_connection, get_post

api_bp = Blueprint("api", __name__)

# Valid sort values for the API
_SORT_MAP = {
    "created_desc": "created DESC",
    "created_asc": "created ASC",
    "title_asc": "title ASC",
    "title_desc": "title DESC",
}

# OpenAPI 3.0 specification (used by /api/docs)
OPENAPI_SPEC = {
    "openapi": "3.0.0",
    "info": {
        "title": "Blog API",
        "version": "1.0.0",
        "description": "REST API for managing blog posts. "
        "Authenticate via X-API-Key header.",
    },
    "servers": [{"url": "/api"}],
    "components": {
        "securitySchemes": {
            "ApiKeyAuth": {
                "type": "apiKey",
                "in": "header",
                "name": "X-API-Key",
            }
        },
        "schemas": {
            "Post": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "published": {"type": "integer", "enum": [0, 1]},
                    "created": {"type": "string", "format": "date-time"},
                },
            },
            "PostInput": {
                "type": "object",
                "required": ["title"],
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "published": {"type": "integer", "enum": [0, 1], "default": 1},
                },
            },
            "PostList": {
                "type": "object",
                "properties": {
                    "posts": {
                        "type": "array",
                        "items": {"$ref": "#/components/schemas/Post"},
                    },
                    "page": {"type": "integer"},
                    "per_page": {"type": "integer"},
                    "total": {"type": "integer"},
                    "total_pages": {"type": "integer"},
                },
            },
            "Error": {
                "type": "object",
                "properties": {"error": {"type": "string"}},
            },
        },
    },
    "security": [{"ApiKeyAuth": []}],
    "paths": {
        "/posts": {
            "get": {
                "summary": "List posts",
                "parameters": [
                    {
                        "name": "page",
                        "in": "query",
                        "schema": {"type": "integer", "default": 1},
                    },
                    {
                        "name": "per_page",
                        "in": "query",
                        "schema": {"type": "integer", "default": 10},
                    },
                    {
                        "name": "q",
                        "in": "query",
                        "schema": {"type": "string"},
                        "description": "Search term",
                    },
                    {
                        "name": "sort",
                        "in": "query",
                        "schema": {
                            "type": "string",
                            "enum": [
                                "created_desc",
                                "created_asc",
                                "title_asc",
                                "title_desc",
                            ],
                            "default": "created_desc",
                        },
                    },
                    {
                        "name": "published",
                        "in": "query",
                        "schema": {
                            "type": "string",
                            "enum": ["0", "1", "all"],
                            "default": "1",
                        },
                    },
                ],
                "responses": {
                    "200": {
                        "description": "Post list",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/PostList"}
                            }
                        },
                    },
                    "401": {"description": "Unauthorized"},
                },
            },
            "post": {
                "summary": "Create a post",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/PostInput"}
                        }
                    },
                },
                "responses": {
                    "201": {"description": "Created"},
                    "400": {"description": "Missing required fields"},
                    "401": {"description": "Unauthorized"},
                },
            },
        },
        "/posts/{id}": {
            "parameters": [
                {
                    "name": "id",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "integer"},
                }
            ],
            "get": {
                "summary": "Get a post",
                "responses": {
                    "200": {
                        "description": "Post",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/Post"}
                            }
                        },
                    },
                    "401": {"description": "Unauthorized"},
                    "404": {"description": "Not found"},
                },
            },
            "put": {
                "summary": "Update a post",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/PostInput"}
                        }
                    },
                },
                "responses": {
                    "200": {"description": "Updated post"},
                    "400": {"description": "Missing required fields"},
                    "401": {"description": "Unauthorized"},
                    "404": {"description": "Not found"},
                },
            },
            "delete": {
                "summary": "Delete a post",
                "responses": {
                    "204": {"description": "Deleted"},
                    "401": {"description": "Unauthorized"},
                    "404": {"description": "Not found"},
                },
            },
        },
    },
}


def _post_to_dict(post):
    """Convert a sqlite3.Row post to a JSON-serializable dict."""
    return {
        "id": post["id"],
        "title": post["title"],
        "content": post["content"],
        "published": post["published"],
        "created": post["created"],
    }


@api_bp.before_request
def check_api_key():
    """Reject requests that do not carry a valid X-API-Key header."""
    key = request.headers.get("X-API-Key", "")
    if key != config.API_KEY:
        return jsonify(
            {"error": "Unauthorized — provide a valid X-API-Key header"}
        ), 401


@api_bp.route("/posts", methods=["GET"])
def api_list_posts():
    """Return a paginated, filtered, sorted list of posts.

    Query parameters:
        page (int): Page number, default 1.
        per_page (int): Results per page, default 10, max 100.
        q (str): Search term for title/content.
        sort (str): One of created_desc, created_asc, title_asc, title_desc.
        published (str): '1' (default), '0', or 'all'.
    """
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 10, type=int), 100)
    search = request.args.get("q", "")
    sort = request.args.get("sort", "created_desc")
    published_filter = request.args.get("published", "1")

    order = _SORT_MAP.get(sort, "created DESC")
    like = f"%{search}%"
    offset = (page - 1) * per_page

    # Build WHERE clause based on published filter
    if published_filter == "all":
        where = "(title LIKE ? OR content LIKE ?)"
        params_count = (like, like)
        params_select = (like, like, per_page, offset)
    elif published_filter == "0":
        where = "published = 0 AND (title LIKE ? OR content LIKE ?)"
        params_count = (like, like)
        params_select = (like, like, per_page, offset)
    else:
        where = "published = 1 AND (title LIKE ? OR content LIKE ?)"
        params_count = (like, like)
        params_select = (like, like, per_page, offset)

    conn = get_db_connection()
    total = conn.execute(
        f"SELECT COUNT(*) FROM posts WHERE {where}", params_count
    ).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM posts WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
        params_select,
    ).fetchall()
    conn.close()

    return jsonify(
        {
            "posts": [_post_to_dict(r) for r in rows],
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": math.ceil(total / per_page) if per_page else 1,
        }
    )


@api_bp.route("/posts/<int:post_id>", methods=["GET"])
def api_get_post(post_id):
    """Return a single post by id, or 404 if not found."""
    conn = get_db_connection()
    post = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    conn.close()
    if post is None:
        return jsonify({"error": "Post not found"}), 404
    return jsonify(_post_to_dict(post))


@api_bp.route("/posts", methods=["POST"])
def api_create_post():
    """Create a new post from a JSON request body.

    Required JSON fields:
        title (str): Post title.

    Optional JSON fields:
        content (str): Post body text, defaults to empty string.
        published (int): 1 (default) or 0.
    """
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Request body must be valid JSON"}), 400

    title = data.get("title", "").strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    content = data.get("content", "")
    published = int(bool(data.get("published", 1)))

    conn = get_db_connection()
    cursor = conn.execute(
        "INSERT INTO posts (title, content, published) VALUES (?, ?, ?)",
        (title, content, published),
    )
    conn.commit()
    new_id = cursor.lastrowid
    post = conn.execute("SELECT * FROM posts WHERE id = ?", (new_id,)).fetchone()
    conn.close()

    response = jsonify(_post_to_dict(post))
    response.status_code = 201
    response.headers["Location"] = f"/api/posts/{new_id}"
    return response


@api_bp.route("/posts/<int:post_id>", methods=["PUT"])
def api_update_post(post_id):
    """Update an existing post from a JSON request body.

    Required JSON fields:
        title (str): New post title.

    Optional JSON fields:
        content (str): New post body.
        published (int): 1 or 0.
    """
    conn = get_db_connection()
    post = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if post is None:
        conn.close()
        return jsonify({"error": "Post not found"}), 404

    data = request.get_json(silent=True)
    if not data:
        conn.close()
        return jsonify({"error": "Request body must be valid JSON"}), 400

    title = data.get("title", post["title"]).strip()
    if not title:
        conn.close()
        return jsonify({"error": "title is required"}), 400

    content = data.get("content", post["content"])
    published = int(bool(data.get("published", post["published"])))

    conn.execute(
        "UPDATE posts SET title = ?, content = ?, published = ? WHERE id = ?",
        (title, content, published, post_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    conn.close()

    return jsonify(_post_to_dict(updated))


@api_bp.route("/posts/<int:post_id>", methods=["DELETE"])
def api_delete_post(post_id):
    """Delete a post by id. Returns 204 No Content on success."""
    conn = get_db_connection()
    post = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if post is None:
        conn.close()
        return jsonify({"error": "Post not found"}), 404

    conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()
    return "", 204
