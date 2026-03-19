"""Flask blog application — main entry point.

Registers the REST API blueprint and serves all web-facing routes.
Run with: python main.py  (or: make run)
"""

import csv
import io
import json
import math
from email.utils import formatdate

from flask import Flask, Response, redirect, render_template, request, url_for, flash
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import config
from api import OPENAPI_SPEC, api_bp
from database import (
    get_db_connection,
    get_post,
    get_published_posts,
    get_all_posts,
    get_stats,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = config.SECRET_KEY

# Rate limiting — default limits apply globally; tighter limits are set per-route in api.py
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "60 per hour"],
    storage_uri="memory://",
)

# Register the REST API blueprint under the /api prefix
app.register_blueprint(api_bp, url_prefix="/api")


# Apply per-endpoint rate limits to the API blueprint's write operations.
# view_functions are available on the app object after register_blueprint.
limiter.limit("10 per minute")(app.view_functions["api.api_create_post"])
limiter.limit("10 per minute")(app.view_functions["api.api_update_post"])
limiter.limit("10 per minute")(app.view_functions["api.api_delete_post"])


# ---------------------------------------------------------------------------
# Web routes
# ---------------------------------------------------------------------------


@app.route("/")
def index():
    """Display a paginated, searchable list of published posts."""
    q = request.args.get("q", "")
    sort = request.args.get("sort", "created_desc")
    page = request.args.get("page", 1, type=int)

    posts, total = get_published_posts(
        page=page,
        per_page=config.POSTS_PER_PAGE,
        search=q,
        sort=sort,
    )
    total_pages = max(1, math.ceil(total / config.POSTS_PER_PAGE))

    return render_template(
        "index.html",
        posts=posts,
        page=page,
        total_pages=total_pages,
        q=q,
        sort=sort,
    )


@app.route("/<int:post_id>")
def post(post_id):
    """Display a single published post."""
    p = get_post(post_id)
    return render_template("post.html", post=p)


@app.route("/create", methods=("GET", "POST"))
def create():
    """Create a new blog post."""
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "")
        published = 1 if request.form.get("published") else 0

        if not title:
            flash("Title is required!")
        else:
            conn = get_db_connection()
            conn.execute(
                "INSERT INTO posts (title, content, published) VALUES (?, ?, ?)",
                (title, content, published),
            )
            conn.commit()
            conn.close()
            flash("Post created successfully!")
            return redirect(url_for("index"))

    return render_template("create.html")


@app.route("/<int:id>/edit", methods=("GET", "POST"))
def edit(id):
    """Edit an existing blog post."""
    p = get_post(id)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "")
        published = 1 if request.form.get("published") else 0

        if not title:
            flash("Title is required!")
        else:
            conn = get_db_connection()
            conn.execute(
                "UPDATE posts SET title = ?, content = ?, published = ? WHERE id = ?",
                (title, content, published, id),
            )
            conn.commit()
            conn.close()
            flash("Post updated successfully!")
            return redirect(url_for("index"))

    return render_template("edit.html", post=p)


@app.route("/<int:id>/delete", methods=("POST",))
def delete(id):
    """Delete a post by id."""
    p = get_post(id)
    conn = get_db_connection()
    conn.execute("DELETE FROM posts WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    flash('"{}" was successfully deleted!'.format(p["title"]))
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Additional web features
# ---------------------------------------------------------------------------


@app.route("/drafts")
def drafts():
    """Display all draft posts."""
    conn = get_db_connection()
    posts = conn.execute(
        "SELECT * FROM posts WHERE published = 0 ORDER BY created DESC"
    ).fetchall()
    conn.close()
    return render_template("drafts.html", posts=posts)


@app.route("/<int:id>/publish", methods=("POST",))
def publish(id):
    """Publish a draft post by setting published = 1."""
    p = get_post(id)
    conn = get_db_connection()
    conn.execute("UPDATE posts SET published = 1 WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    flash('"{}" published successfully!'.format(p["title"]))
    return redirect(url_for("drafts"))


@app.route("/stats")
def stats():
    """Display blog statistics."""
    data = get_stats()
    return render_template("stats.html", stats=data)


@app.route("/export/csv")
def export_csv():
    """Export all posts (including drafts) as a CSV file download."""
    posts = get_all_posts()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "title", "content", "published", "created"])
    for p in posts:
        writer.writerow(
            [p["id"], p["title"], p["content"], p["published"], p["created"]]
        )
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=posts.csv"},
    )


@app.route("/rss")
def rss():
    """Serve an RSS 2.0 feed of the latest 10 published posts."""
    conn = get_db_connection()
    posts = conn.execute(
        "SELECT * FROM posts WHERE published = 1 ORDER BY created DESC LIMIT 10"
    ).fetchall()
    conn.close()

    base_url = request.url_root.rstrip("/")
    items = ""
    for p in posts:
        pub_date = formatdate(usegmt=True)
        link = f"{base_url}/{p['id']}"
        desc = (
            (p["content"] or "")[:200]
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        title = (
            (p["title"] or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        items += (
            f"<item>"
            f"<title>{title}</title>"
            f"<link>{link}</link>"
            f"<description>{desc}</description>"
            f"<pubDate>{pub_date}</pubDate>"
            f"<guid>{link}</guid>"
            f"</item>"
        )

    feed = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0">'
        "<channel>"
        f"<title>Blog</title>"
        f"<link>{base_url}/</link>"
        "<description>Latest blog posts</description>"
        f"{items}"
        "</channel>"
        "</rss>"
    )
    return Response(feed, mimetype="application/rss+xml")


@app.route("/sitemap.xml")
def sitemap():
    """Generate a sitemap.xml for search engines."""
    conn = get_db_connection()
    posts = conn.execute("SELECT id, created FROM posts WHERE published = 1").fetchall()
    conn.close()

    base_url = request.url_root.rstrip("/")
    urls = [
        f"<url><loc>{base_url}/</loc></url>",
        f"<url><loc>{base_url}/stats</loc></url>",
    ]
    for p in posts:
        lastmod = (p["created"] or "")[:10]
        urls.append(
            f"<url><loc>{base_url}/{p['id']}</loc><lastmod>{lastmod}</lastmod></url>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(urls)
        + "</urlset>"
    )
    return Response(xml, mimetype="application/xml")


@app.route("/api/docs")
def api_docs():
    """Render interactive Swagger UI documentation for the REST API."""
    return render_template("api_docs.html", spec=json.dumps(OPENAPI_SPEC))


if __name__ == "__main__":
    app.run(debug=True)
