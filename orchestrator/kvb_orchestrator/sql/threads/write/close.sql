DELETE FROM threads WHERE channel = '' AND id NOT IN (SELECT thread FROM thread_recipients) AND id NOT IN (SELECT thread FROM thread_replies)
