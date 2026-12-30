CREATE TABLE IF NOT EXISTS circles (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  item TEXT NOT NULL,
  proof TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS circle_members (
  circle TEXT NOT NULL REFERENCES circles (id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('agent', 'person', 'circle')),
  member TEXT NOT NULL,
  place INTEGER NOT NULL,
  PRIMARY KEY (circle, kind, member)
);
