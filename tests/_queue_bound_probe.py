"""Prints why a job started below this process stays with session s1, or None."""

from kvb_org_queue.support import QUEUE, _load

if __name__ == "__main__":
    print(_load(QUEUE).bound(["make", "unit"], "s1").stays)
