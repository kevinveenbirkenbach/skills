"""Returns:
    The hosts of an Ansible YAML inventory as galaxy_hosts.loaded() gives it
    (406 decisions 3 to 5): per host the groups holding it and the four
    hardware fields of its plaque, read in time linear in the inventory's
    groups and links, with a cap on its groups and hosts.
"""

from __future__ import annotations

import re
from collections.abc import Callable

HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")
GROUP = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,:+/()@_-]{0,79}")
IMPLICIT = frozenset({"all", "ungrouped"})
DISKS_LIMIT = 16
GROUPS_LIMIT = 4096
HOSTS_LIMIT = 512
GROUP_VERTEX = "group"
NODE_VERTEX = "node"
HARDWARE_TEXT = ("class", "cpu", "ram")
TOO_LARGE = f"more than {GROUPS_LIMIT} groups or {HOSTS_LIMIT} hosts"
Nodes = dict[int, dict]
Groups = dict[str, set[int]]
Vertex = tuple[str, object]


class TooLarge(ValueError):
    """Args:
        What walked() raises for an inventory past GROUPS_LIMIT or
        HOSTS_LIMIT.
    """


def hosts_into(entry: dict, hosts: object) -> None:
    if not isinstance(hosts, dict):
        return
    for host, own in hosts.items():
        if isinstance(host, str) and HOST.fullmatch(host) and (isinstance(own, dict) or host not in entry["hosts"]):
            entry["hosts"][host] = own


def children_of(node: dict) -> list[tuple[str, object]]:
    children = node.get("children")
    return [(child, below) for child, below in children.items() if isinstance(child, str) and GROUP.fullmatch(child)] if isinstance(children, dict) else []


def walked(data: object) -> tuple[Nodes, Groups]:
    """Returns:
        (nodes, groups) of an Ansible YAML inventory, walked iteratively:
        per group mapping, by identity and read once however often an alias
        repeats it, its direct hosts with their own variables and its child
        group names; per group name the mappings listed under it, so a group
        listed twice holds both. TooLarge past GROUPS_LIMIT group names or
        HOSTS_LIMIT hosts.
    """
    nodes: Nodes = {}
    groups: Groups = {}
    hosts: set[str] = set()
    stack = [(name, node) for name, node in data.items() if isinstance(name, str) and GROUP.fullmatch(name)] if isinstance(data, dict) else []
    while stack:
        name, node = stack.pop()
        if not isinstance(node, dict):
            continue
        groups.setdefault(name, set()).add(id(node))
        if id(node) not in nodes:
            stack.extend(read_node(node, nodes, hosts))
        if len(groups) > GROUPS_LIMIT or len(hosts) > HOSTS_LIMIT:
            raise TooLarge(TOO_LARGE)
    return nodes, groups


def read_node(node: dict, nodes: Nodes, hosts: set[str]) -> list[Vertex]:
    """Returns:
        The (child, mapping) pairs below node, once it is kept in nodes and
        its hosts added to hosts.
    """
    entry = nodes[id(node)] = {"hosts": {}, "children": []}
    hosts_into(entry, node.get("hosts"))
    hosts.update(entry["hosts"])
    below = children_of(node)
    entry["children"] = [child for child, _ in below]
    return below


def below_of(vertex: Vertex, nodes: Nodes, groups: Groups) -> list[Vertex]:
    kind, key = vertex
    if kind == GROUP_VERTEX:
        return [(NODE_VERTEX, node) for node in groups[key]]
    return [(GROUP_VERTEX, child) for child in nodes[key]["children"] if child in groups]


class Components:
    """Args:
        below: the vertices right below a vertex, whose strongly connected
            components of() finds by Tarjan's walk, iteratively.
    """

    def __init__(self, below: Callable[[tuple], list[tuple]]) -> None:
        self.below = below
        self.index: dict[tuple, int] = {}
        self.low: dict[tuple, int] = {}
        self.stack: list[tuple] = []
        self.on: set[tuple] = set()
        self.found: list[list[tuple]] = []

    def enter(self, vertex: tuple, work: list) -> None:
        self.index[vertex] = self.low[vertex] = len(self.index)
        self.stack.append(vertex)
        self.on.add(vertex)
        work.append((vertex, iter(self.below(vertex))))

    def leave(self, vertex: tuple, work: list) -> None:
        if work:
            parent = work[-1][0]
            self.low[parent] = min(self.low[parent], self.low[vertex])
        if self.low[vertex] != self.index[vertex]:
            return
        component = [self.stack.pop()]
        while component[-1] != vertex:
            component.append(self.stack.pop())
        self.on.difference_update(component)
        self.found.append(component)

    def walk(self, root: tuple) -> None:
        work: list = []
        self.enter(root, work)
        while work:
            vertex, children = work[-1]
            child = next(children, None)
            if child is None:
                work.pop()
                self.leave(vertex, work)
            elif child not in self.index:
                self.enter(child, work)
            elif child in self.on:
                self.low[vertex] = min(self.low[vertex], self.index[child])

    def of(self, roots: list[tuple]) -> list[list[tuple]]:
        """Returns:
            The components of everything below roots, each after every
            component below it; groups that hold each other through a cycle
            share one, so they hold the same hosts whatever group the walk
            starts from.
        """
        for root in roots:
            if root not in self.index:
                self.walk(root)
        return self.found


def reach(nodes: Nodes, groups: Groups) -> dict[Vertex, frozenset]:
    """Returns:
        The hosts of every group and mapping of walked(): its own and those
        of everything below it, computed once per Components() component
        from the components below it.
    """
    def below(vertex: tuple) -> list[tuple]:
        return below_of(vertex, nodes, groups)

    memo: dict[Vertex, frozenset] = {}
    for component in Components(below).of([(GROUP_VERTEX, name) for name in groups]):
        inside = set(component)
        own = [nodes[vertex[1]]["hosts"] for vertex in component if vertex[0] == NODE_VERTEX]
        memo.update(dict.fromkeys(component, frozenset().union(*own, *(memo[one] for vertex in component for one in below(vertex) if one not in inside))))
    return memo


def text_of(value: object) -> str | None:
    return value if isinstance(value, str) and TEXT.fullmatch(value) else None


def hardware_of(own: object) -> dict | None:
    """Returns:
        {class, cpu, ram, disks} of a host's hardware variable: each text a
        plain string of TEXT, None otherwise, disks the first DISKS_LIMIT of
        them; None without a hardware mapping. Every other variable of the
        host stays unread.
    """
    found = own.get("hardware") if isinstance(own, dict) else None
    if not isinstance(found, dict):
        return None
    disks = found.get("disks") if isinstance(found.get("disks"), list) else []
    return {**{key: text_of(found.get(key)) for key in HARDWARE_TEXT}, "disks": [disk for disk in map(text_of, disks[:DISKS_LIMIT]) if disk is not None]}


def inventory(data: object) -> dict[str, dict]:
    """Args:
        data: an Ansible YAML inventory as galaxy_hosts.loaded() gives it.

    Returns:
        Per host name {groups, hardware}: every group holding it, directly
        or through a child group, without the implicit all and ungrouped,
        and hardware_of() its own variables, the first that holds one.
    """
    nodes, groups = walked(data)
    memo = reach(nodes, groups)
    found: dict[str, dict] = {}
    for name in groups:
        for host in memo[(GROUP_VERTEX, name)]:
            found.setdefault(host, {"groups": set(), "hardware": None})["groups"].update({name} - IMPLICIT)
    for entry in nodes.values():
        for host, own in entry["hosts"].items():
            found[host]["hardware"] = found[host]["hardware"] or hardware_of(own)
    return found
