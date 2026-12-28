const QueueShares = (() => {
  "use strict";
  const GIGA = 1e9;
  const CPU_REASON = /\bCPU\b/;
  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param key - a RESOURCES key.
   * @param value - an amount of it, or null.
   * @returns {string} CPU in whole percent, RAM and disk in GB with one decimal, "–" without a number.
   */
  function amount(key, value) {
    if (typeof value !== "number") {
      return "–";
    }
    const shown = key === "cpu_percent" ? `${Math.round(Math.abs(value))} %` : `${(Math.abs(value) / GIGA).toFixed(1).replace(/\.0$/, "")} GB`;
    return value < 0 ? `−${shown}` : shown;
  }

  /** @returns {boolean} whether one of jobs waits and its reason names the processor (476). */
  const waitsForCpu = (jobs) => (jobs || []).some((job) => job.status === "waiting" && CPU_REASON.test(String(job.reason || "")));

  /**
   * @param share - {jobs, percent} of late_waits, or null.
   * @returns {string} "<percent> % of <jobs> jobs", "" without a share.
   */
  const lateShare = (share) => (share && typeof share.percent === "number" && typeof share.jobs === "number" ? `${share.percent} % of ${share.jobs} jobs` : "");

  /**
   * @param learned - what `queue.py learned --json` printed, or null.
   * @returns {string} the share of jobs that waited longer than its late_waits.minutes before the lane for short jobs
   * first let one start and since (454); without a share since, that it follows a day after that start or that no job
   * used the lane yet; "" without a share before.
   */
  function late(learned) {
    const found = learned && learned.late_waits;
    const before = found ? lateShare(found.before) : "";
    if (!before) {
      return "";
    }
    const since = lateShare(found.after) || (typeof found.since === "number" ? "counted a day after its first job" : "no job used it yet");
    return `Waited over ${found.minutes} min: ${before} before the lane for short jobs · since: ${since}`;
  }

  /**
   * @param jobs - state.queue_jobs, or null.
   * @param learned - what `queue.py learned --json` printed, or null: its load_limits.band_high caps the CPU room.
   * @returns {Object|null} the gauge of the queue head (285, decision 7): {cpu, ram, share, held, absolute, flexible, text};
   * cpu (percent) and ram (bytes) the room the priority jobs leave to the others: the host's free share up to the band's
   * top less what waiting flexible jobs reserve, 0 while an absolute job holds the queue, null without free figures;
   * share cpu as percent of the band; null while no job has priority.
   */
  function priorityRoom(jobs, learned) {
    const rows = jobs || [];
    const of = (mode) => rows.filter((job) => job.priority && job.priority.mode === mode);
    const absolute = of("absolute").length;
    const flexible = of("flexible");
    if (!absolute && !flexible.length) {
      return null;
    }
    const free = (rows.find((job) => job.free && finite(job.free.cpu_percent)) || {}).free || null;
    const high = learned && learned.load_limits && finite(learned.load_limits.band_high) ? learned.load_limits.band_high : 100;
    const reserved = (key) => flexible.filter((job) => job.status === "waiting" && job.needs && finite(job.needs[key])).reduce((sum, job) => sum + job.needs[key], 0);
    const left = (value) => (absolute ? 0 : Math.max(0, value));
    const cpu = free ? left(free.cpu_percent - (100 - high) - reserved("cpu_percent")) : null;
    const ram = free && finite(free.ram_bytes) ? left(free.ram_bytes - reserved("ram_bytes")) : null;
    const text = absolute ? `Absolute priority holds every other job but light ones: ${absolute} absolute`
      : `Flexible priority leaves ${amount("cpu_percent", cpu)} CPU and ${amount("ram_bytes", ram)} RAM to the other jobs`;
    return {cpu, ram, share: cpu === null ? null : Math.min(100, Math.round((100 * cpu) / high)), held: absolute > 0, absolute, flexible: flexible.length, text};
  }

  return {amount, waitsForCpu, late, priorityRoom};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueShares;
}
