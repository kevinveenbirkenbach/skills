SELECT notes.note, notes.release, notes.blob, notes.written, notes.head, authors.agent, authors.blob, authors.version
FROM notes
LEFT JOIN authors ON authors.note = notes.note
WHERE json_extract(notes.head, '$.applies') != ''
ORDER BY notes.written DESC, notes.note
