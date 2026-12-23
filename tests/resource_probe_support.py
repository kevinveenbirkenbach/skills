from __future__ import annotations

from hub_support import HUB

MODULE = HUB / "templates" / "resources.js"
T = 1_760_000_000
FIXTURE = """
const asleep = {name: "0000:01:00.0", asleep: true};
const awake = (util, used) => ({name: "0000:01:00.0", util, vram_used: used, vram_total: 1000});
const unread = {name: "0000:01:00.0", util: null, vram_used: null, vram_total: null, error: "@MISMATCH@"};
const row = (t, cpu, ram, waiting, gpu, disks, queued) => ({t, cpu, ram, swap: 0, load: 1, disks, gpus: [gpu], queue: {waiting, active: 1, ...queued}});
const head = (id, waited_s, reason) => ({id, kind: "job", waited_s, reason});
const root = [{mount: "/", used: 250, total: 1000}];
const samples = [
  row(T, 20, 30, 0, asleep, root),
  row(T + 60, 40, 45, 2, asleep, root),
  row(T + 120, 45, 40, 3, awake(80, 500), [...root, {mount: "/mnt", used: 1, total: 4}]),
  row(T + 180, 70, 40, 3, awake(90, 600), root, {head: head("quality-high-1002", 599, "@BESIDE@")}),
  row(T + 240, 30, 30, 1, awake(10, 100), root, {head: head("quality-high-1002", 600, "@ESCALATED@"), jobs: {"quality-high-1002": {agent: "Old", task: "a"}}}),
  row(T + 300, 35, 30, 0, unread, root, {head: head("quality-high-1002", 660, "@RAM@"), hung: ["test-1001"], jobs: {"quality-high-1002": {agent: "Stage", task: "a"}, "test-1001": {agent: "Docs", task: "work/gone"}, "other-9": {agent: "X", task: "y"}}}),
  row(T + 5000, 10, 10, 1, asleep, root, {hung: ["test-1001"]}),
  row(T + 5060, 10, 10, 0, asleep, root, {head: head("deploy-1003", 1200, "@BEHIND@")}),
];
const tokens = [
  {t: T, agent: "Skills", model: "opus", input: 10, output: 20, cache_read: 300, cache_write: 40},
  {t: T, agent: "Stage", model: "opus", input: 1, output: 2, cache_read: 3, cache_write: 4},
  {t: T, agent: "Skills", model: "haiku", input: 5, output: 0, cache_read: 0, cache_write: 0},
  {t: T + 3600, agent: "Stage", model: "opus", input: 500, output: 0, cache_read: 0, cache_write: 0},
  {t: "x", agent: "Bad", model: "opus", input: 1, output: 0, cache_read: 0, cache_write: 0},
];
"""
BESIDE = "quality-high runs only beside test-nostack, but test runs"
ESCALATED = f"escalated post: {BESIDE}"
RAM = "RAM 56 % used + 37 % still to come reach the limit 85 %"
BEHIND = "waits in line behind test-1001"
MISMATCH = "Failed to initialize NVML: Driver/library version mismatch"
FIXTURE = FIXTURE.replace("@BESIDE@", BESIDE).replace("@ESCALATED@", ESCALATED).replace("@RAM@", RAM).replace("@BEHIND@", BEHIND).replace("@MISMATCH@", MISMATCH)
QH = "quality-high-1002"
