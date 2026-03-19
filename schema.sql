CREATE TABLE IF NOT EXISTS posts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    title     TEXT NOT NULL,
    content   TEXT NOT NULL,
    published INTEGER NOT NULL DEFAULT 1,
    created   TEXT NOT NULL DEFAULT (datetime('now'))
);
