INSERT INTO thread_marks (thread, recipient, transport, mark, ts) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
