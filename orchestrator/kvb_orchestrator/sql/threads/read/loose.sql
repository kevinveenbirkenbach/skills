SELECT threads.id AS id FROM threads JOIN thread_replies ON thread_replies.thread = threads.id WHERE threads.channel = '' AND thread_replies.recipient = ? AND thread_replies.transport = ? LIMIT 1
