# Mayday silence

A mayday holds radio silence two hours, except `--no-silence` or under
another's silence, which notify the operator instead: a hook refuses every
Edit, Write and Bash command except those the config's `never_block` and
`mayday_allow` start with and bare `radio.py` calls (text in single quotes,
no shell operators), until its sender runs `radio.py clear` once resolved.
The sender keeps working; a helper joins with `radio.py assist`. Never
clear another agent's mayday; `--force` only on the operator's order.
