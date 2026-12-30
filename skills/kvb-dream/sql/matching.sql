SELECT notes.note, notes.release, notes.blob, notes.written, notes.head, authors.agent, authors.blob, authors.version
FROM words
JOIN notes ON notes.id = words.rowid
LEFT JOIN authors ON authors.note = notes.note
WHERE words MATCH ?
ORDER BY bm25(words, 4.0, 2.0, 1.0), notes.note
