"""Database initialization and migration script.

Run once to create the database and apply schema migrations.
Usage: python init_db.py
"""

import sqlite3
from config import DATABASE


def init_db():
    """Create the posts table and add missing columns to existing databases."""
    conn = sqlite3.connect(DATABASE)

    # Create table if it does not exist
    conn.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            title     TEXT NOT NULL,
            content   TEXT NOT NULL,
            published INTEGER NOT NULL DEFAULT 1,
            created   TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)

    conn.commit()
    conn.close()
    print(f"Database '{DATABASE}' initialized successfully.")


if __name__ == "__main__":
    init_db()
