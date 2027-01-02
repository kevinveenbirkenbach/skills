DELETE FROM mirrored_members WHERE NOT EXISTS (SELECT 1 FROM circle_sources WHERE circle_sources.source = mirrored_members.source AND circle_sources.target = mirrored_members.target)
