const HarbourBench = (() => {
  "use strict";
  const TOOLS = {
    "tool-saw": ["Edit", "MultiEdit", "NotebookEdit"],
    "tool-hammer": ["Bash"],
    "tool-spyglass": ["Read"],
    "tool-compass": ["Grep", "Glob", "LS"],
    "tool-quill": ["Write"],
    "tool-horn": ["Agent", "Task"],
    "tool-lantern": ["WebFetch", "WebSearch"],
    "tool-square": [],
  };
  const SKILLS = "tool-square";
  const BOARD = "tool-board";
  const BOARD_W = 2.2;
  const BOARD_LIFT = 2.9;
  const TOOL_K = 0.55;
  const TOOL_STEP = 0.26;
  const TOOL_INSET = 0.14;
  const PLANK = 0.16;
  const PLANKS = 4;
  const LONG = 40;
  const DIM = 0.25;
  const HOUR = 3600;

  const levelOf = (table, name) => table.levels.findIndex((level) => level.id === table.sprites.find((entry) => entry.name === name).levels[0]);
  const worldOf = (table, name) => table.sprites.find((entry) => entry.name === name).world;
  const workerOf = (model, key) => model.workers.find((one) => one.key === key) || null;

  /**
   * @param {Object} bench a scene bench {key, id, x, top, floor}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object} the tool board's box on the shed wall above the bench, BOARD_W wide.
   */
  function boardBox(bench, table) {
    const [w, h] = worldOf(table, BOARD);
    const height = (h * BOARD_W) / w;
    return {x: bench.x - 0.1, y: bench.top - BOARD_LIFT, w: BOARD_W, h: height};
  }

  /**
   * @param {Object} workpiece a model worker's workpiece {id, boards}.
   * @param {Object} bench its scene bench.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} {name, x, y, w, h} of at most PLANKS boards stacked on the bench top, a long board for a file
   * that changed LONG lines or more, a short one for the rest.
   */
  function planks(workpiece, bench, table) {
    return workpiece.boards.slice(0, PLANKS).map((board, at) => {
      const name = board.added + board.removed >= LONG ? "board-long" : "board-short";
      const [w, h] = worldOf(table, name);
      return {name, x: bench.x + 0.1, y: bench.top - (at + 1) * PLANK, w, h: Math.min(h, PLANK)};
    });
  }

  /**
   * @param {Object} model HarbourModel.build().
   * @param {Object} scene the scene so far {benches, ...}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} per bench the tool board entity tools:<key> (kind bench, its worker as owner) and, for a worker
   * with a workpiece, the workpiece entity diff:<key> over its boards, labelled with its files and diffstat, review the
   * pending review it shows.
   */
  function entities(model, scene, table) {
    return (scene.benches || []).flatMap((bench) => {
      const one = workerOf(model, bench.key);
      const name = one ? one.label : bench.key;
      const found = [{id: `tools:${bench.key}`, kind: "bench", label: `Tool board: the tools and skills ${name} used in the last hour`, box: boardBox(bench, table),
        principals: [bench.key], owner: bench.id, level: levelOf(table, BOARD)}];
      const piece = one && one.workpiece && one.workpiece.boards.length ? one.workpiece : null;
      if (piece) {
        const shown = planks(piece, bench, table);
        const [added, removed] = ["added", "removed"].map((side) => piece.boards.reduce((sum, board) => sum + board[side], 0));
        const files = piece.boards.length === 1 ? "1 file" : `${piece.boards.length} files`;
        found.push({id: `diff:${bench.key}`, kind: "bench", label: `Workpiece: ${files} · +${added} −${removed}`, review: piece.id, principals: [bench.key], owner: bench.id,
          level: levelOf(table, "board-short"), box: {x: bench.x + 0.1, y: shown.at(-1).y, w: Math.max(...shown.map((board) => board.w)), h: shown.length * PLANK}});
      }
      return found;
    });
  }

  /**
   * @param {Object} model HarbourModel.build().
   * @param {Object} scene the scene so far {benches, ...}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} per bench the tool board and one tool of TOOLS beside the other on it, all bound to tools:<key>,
   * and the boards of its worker's workpiece bound to diff:<key>.
   */
  function sprites(model, scene, table) {
    const depth = (name) => table.sprites.find((entry) => entry.name === name).depth;
    const sprite = (name, state, entity, box, part = "") => ({id: `${state}/${name}${part}`, sprite: name, state, entity, ...box, depth: depth(name), face: null});
    return (scene.benches || []).flatMap((bench) => {
      const state = `tools:${bench.key}`;
      const board = boardBox(bench, table);
      const tools = Object.keys(TOOLS).map((name, at) => {
        const [w, h] = worldOf(table, name);
        return sprite(name, state, state, {x: board.x + TOOL_INSET + at * TOOL_STEP, y: board.y + TOOL_INSET, w: w * TOOL_K, h: h * TOOL_K});
      });
      const one = workerOf(model, bench.key);
      const piece = one && one.workpiece ? one.workpiece : null;
      const boards = piece ? planks(piece, bench, table).map((plank, at) => sprite(plank.name, `diff:${bench.key}`, `diff:${bench.key}`, plank, `/${at}`)) : [];
      return [sprite(BOARD, state, state, board), ...tools, ...boards];
    });
  }

  /**
   * @param {Object|null} tools the /api/usage answer grouped by tool for one agent, null while unread.
   * @param {Object|null} skills the answer grouped by skill, null while unread.
   * @returns {Object} {lit, skills}: lit the Set of tool sprites whose tools the rows name, SKILLS while any skill
   * row is there; skills the skill names, by tokens.
   */
  function lit(tools, skills) {
    const keys = (answer) => (answer && Array.isArray(answer.rows) ? answer.rows.map((row) => row && row.key).filter((key) => typeof key === "string" && key) : []);
    const used = new Set(keys(tools));
    const named = keys(skills);
    const found = new Set(Object.entries(TOOLS).filter(([, names]) => names.some((name) => used.has(name))).map(([sprite]) => sprite));
    if (named.length) {
      found.add(SKILLS);
    }
    return {lit: found, skills: named};
  }

  /**
   * @param {Object} sprite a scene sprite.
   * @param {Map} known agent key to lit()'s answer, read for the benches in view at the workbench level.
   * @returns {Object|null} the tween step of a tool on a board: dimmed to DIM and still while its agent's answer does
   * not light it or is unread; null for every other sprite.
   */
  function look(sprite, known) {
    if (!Object.hasOwn(TOOLS, sprite.sprite) || typeof sprite.state !== "string" || !sprite.state.startsWith("tools:")) {
      return null;
    }
    const found = known.get(sprite.state.slice("tools:".length));
    return found && found.lit.has(sprite.sprite) ? null : {alpha: DIM, still: true};
  }

  /**
   * @param {string} agent the agent's name as the usage rows carry it.
   * @param {number} now the moment, seconds.
   * @returns {string[]} the two /api/usage queries of the last HOUR: grouped by tool and by skill.
   */
  const queries = (agent, now) => ["tool", "skill"].map((group) => `/api/usage?${new URLSearchParams({group, since: String(Math.floor(now - HOUR)), agent})}`);

  return {TOOLS, SKILLS, DIM, HOUR, LONG, PLANKS, entities, sprites, lit, look, queries};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourBench;
}
