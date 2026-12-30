CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY,
  note TEXT NOT NULL,
  release TEXT NOT NULL,
  stamp TEXT NOT NULL,
  blob TEXT NOT NULL,
  written REAL NOT NULL,
  head TEXT NOT NULL,
  UNIQUE (note, release)
);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5 (name, description, body, tokenize = 'unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS note_gone AFTER DELETE ON notes
BEGIN
  DELETE FROM words WHERE rowid = OLD.id;
END;
CREATE TABLE IF NOT EXISTS authors (note TEXT PRIMARY KEY, agent TEXT NOT NULL, at INTEGER NOT NULL, blob TEXT NOT NULL, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
