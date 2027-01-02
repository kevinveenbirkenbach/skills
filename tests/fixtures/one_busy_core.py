import time

LIMIT = 120

end = time.monotonic() + LIMIT
while time.monotonic() < end:
    pass
