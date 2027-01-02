SELECT recipient, transport, name, endpoint, message, event, problem FROM thread_recipients WHERE thread = ? ORDER BY transport, place
