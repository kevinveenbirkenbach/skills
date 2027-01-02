CREATE TABLE IF NOT EXISTS channels (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  item TEXT NOT NULL,
  proof TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_circles (
  channel TEXT NOT NULL REFERENCES channels (id) ON DELETE CASCADE,
  circle TEXT NOT NULL,
  place INTEGER NOT NULL,
  PRIMARY KEY (channel, circle)
);
CREATE TABLE IF NOT EXISTS channel_transports (
  channel TEXT NOT NULL REFERENCES channels (id) ON DELETE CASCADE,
  transport TEXT NOT NULL CHECK (transport IN ('radio', 'matrix', 'mail')),
  place INTEGER NOT NULL,
  PRIMARY KEY (channel, transport)
);
CREATE TABLE IF NOT EXISTS circle_sources (
  circle TEXT PRIMARY KEY,
  source TEXT NOT NULL CHECK (source IN ('matrix', 'openproject')),
  target TEXT NOT NULL,
  problem TEXT NOT NULL,
  item TEXT NOT NULL,
  proof TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS mirrored_members (
  source TEXT NOT NULL,
  target TEXT NOT NULL,
  member TEXT NOT NULL,
  name TEXT NOT NULL,
  place INTEGER NOT NULL,
  PRIMARY KEY (source, target, member)
);
