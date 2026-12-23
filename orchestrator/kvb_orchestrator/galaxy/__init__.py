from __future__ import annotations

from .. import galaxy_hosts, harbour, harbour_steer, slowlog
from . import citadel, orders, stations, surface, world
from .checkouts import FACTS_LIMIT, FACTS_ROUTE, WANTED_ROUTE, record, wanted

READS = {slowlog.SLOW_ROUTE: slowlog.read, harbour.VIEW_ROUTE: harbour_steer.read,world.VIEW_ROUTE: stations.read, world.SURFACE_ROUTE: surface.read, citadel.ROUTE: citadel.read}
ANSWERS = {**dict.fromkeys(harbour_steer.ROUTES.values(), harbour_steer.answer), **dict.fromkeys((*world.ROUTES, citadel.ROUTE), world.refused), **dict.fromkeys(orders.ROUTES, orders.answer), **dict.fromkeys(galaxy_hosts.ROUTES, galaxy_hosts.answer)}
__all__ = ["ANSWERS", "FACTS_LIMIT", "FACTS_ROUTE", "READS", "WANTED_ROUTE", "record", "wanted"]
