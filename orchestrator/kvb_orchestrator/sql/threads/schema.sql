CREATE TABLE IF NOT EXISTS threads (
  id TEXT PRIMARY KEY,
  channel TEXT NOT NULL,
  title TEXT NOT NULL,
  words TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS thread_recipients (
  thread TEXT NOT NULL REFERENCES threads (id) ON DELETE CASCADE,
  recipient TEXT NOT NULL,
  transport TEXT NOT NULL,
  place INTEGER NOT NULL,
  name TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  message TEXT NOT NULL,
  reference TEXT NOT NULL,
  event TEXT NOT NULL,
  problem TEXT NOT NULL,
  PRIMARY KEY (thread, recipient, transport)
);
CREATE INDEX IF NOT EXISTS thread_messages ON thread_recipients (message);
CREATE INDEX IF NOT EXISTS thread_events ON thread_recipients (event);
CREATE TABLE IF NOT EXISTS thread_marks (
  thread TEXT NOT NULL,
  recipient TEXT NOT NULL,
  transport TEXT NOT NULL,
  mark TEXT NOT NULL CHECK (mark IN ('sent', 'delivered', 'read', 'replied')),
  ts REAL NOT NULL,
  PRIMARY KEY (thread, recipient, transport, mark),
  FOREIGN KEY (thread, recipient, transport) REFERENCES thread_recipients (thread, recipient, transport) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS thread_replies (
  id TEXT PRIMARY KEY,
  thread TEXT NOT NULL REFERENCES threads (id) ON DELETE CASCADE,
  recipient TEXT NOT NULL,
  transport TEXT NOT NULL,
  name TEXT NOT NULL,
  words TEXT NOT NULL,
  ts REAL NOT NULL
);
