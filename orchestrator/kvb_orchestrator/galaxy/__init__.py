from __future__ import annotations

from .. import harbour, harbour_steer
from . import citadel, orders, surface, world
from .checkouts import FACTS_LIMIT, FACTS_ROUTE, WANTED_ROUTE, record, wanted

READS = {harbour.VIEW_ROUTE: harbour_steer.read, world.VIEW_ROUTE: world.read, world.SURFACE_ROUTE: surface.read, citadel.ROUTE: citadel.read}
ANSWERS = {**dict.fromkeys(harbour_steer.ROUTES.values(), harbour_steer.answer), **dict.fromkeys((*world.ROUTES, citadel.ROUTE), world.refused), **dict.fromkeys(orders.ROUTES, orders.answer)}
__all__ = ["ANSWERS", "FACTS_LIMIT", "FACTS_ROUTE", "READS", "WANTED_ROUTE", "record", "wanted"]
