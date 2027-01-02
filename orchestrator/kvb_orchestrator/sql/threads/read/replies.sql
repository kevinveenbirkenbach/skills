SELECT id, recipient, transport, name, words, ts FROM thread_replies WHERE thread = ? ORDER BY ts, rowid
