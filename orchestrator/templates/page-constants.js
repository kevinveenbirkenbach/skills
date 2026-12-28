  const NS = "http://www.w3.org/2000/svg";
  const NONCE = document.currentScript ? document.currentScript.nonce : "";
  const ACTIVE_BEAT = 900;
  const DAY = 86400;
  const NEVER_FROM = 253370764800;
  const HUMAN = "Operator";
  const PRESETS = [[3600, "1 h"], [21600, "6 h"], [DAY, "24 h"], [7 * DAY, "7 d"], [30 * DAY, "30 d"], [0, "all"]];
  const RANGE_CYCLE = [DAY, 7 * DAY, 30 * DAY, 0];
  const PARTS = [["user", "User"], ["assistant", "Assistant"], ["tool_call", "Tool call"], ["tool_result", "Tool result"], ["system", "System"]];
  const PART_TONES = {user: "info", assistant: "ok", tool_call: "violet", tool_result: "teal", system: "neutral"};
  const KIND_TONES = {radio: "teal", review: "info", ask: "warn", decision: "violet", operator: "bad", register: "neutral", rename: "info", cron: "teal", rule: "ok", approval: "ok", run: "info", github: "violet", transcript: "neutral"};
  const AUDIT_VIEW = ["audit", "Audit"];
  const ITEM_LABELS = {review: "Review", ask: "Ask", decision: "Choice", operator: "Operator", rule: "Rule request"};
  const NIGHT = {day: ["Day", "ok"], drain: ["Draining", "warn"], suspend: ["Suspended", "violet"]};
  const ACTIONS = [
    ["clear-mayday", "Cancel mayday", "Lift the radio silence of the active mayday?", "Cancel mayday: lift the radio silence so the agents write again; your passkey signs it"],
    ["drain", "Drain", "Drain all agents: finish the current task, accept nothing new (kvb-agent-drain)?", "Drain: the agents finish their task and take nothing new; your passkey signs it"],
    ["suspend", "Suspend", "Suspend all agents: park work, write the handover, idle (kvb-agent-suspend)?", "Suspend: the agents park their work, write the handover and idle; your passkey signs it"],
    ["resume", "Resume", "Resume all agents from their handover (kvb-agent-resume)?", "Resume: all agents continue from their handover; your passkey signs it"],
  ];
  const UPLOAD_LIMIT = 50 * 1024 * 1024;
  const STREAM_KEEP = 5000;
  const STREAM_WAIT = 20;
  const RADIO_CLASSES = {
    post: {label: "Post", tone: "info", icon: "bi-envelope", carrier: "letter"},
    call: {label: "Call", tone: "info", icon: "bi-telephone", carrier: "telephone"},
    newsletter: {label: "Newsletter", tone: "teal", icon: "bi-newspaper", carrier: "newspaper"},
    broadcast: {label: "Broadcast", tone: "teal", icon: "bi-broadcast", carrier: "waves"},
    mayday: {label: "Mayday", tone: "bad", icon: "bi-life-preserver", carrier: "siren"},
    "pan-pan": {label: "Pan-Pan", tone: "warn", icon: "bi-exclamation-triangle", carrier: "beacon"},
    security: {label: "Sécurité", tone: "violet", icon: "bi-shield-exclamation", carrier: "shield"},
    receipt: {label: "Read", tone: "neutral", icon: "bi-check2-all", carrier: null},
    grant: {label: "Grant", tone: "ok", icon: "bi-box-arrow-in-up", carrier: "crate"},
  };
  const CLASSES = Object.fromEntries(Object.entries(RADIO_CLASSES).map(([cls, row]) => [cls, row.label]));
  const PILLS = Object.fromEntries(Object.entries(RADIO_CLASSES).map(([cls, row]) => [cls, row.tone]));
  const RUNNER_DOWN = "Runner down: queued jobs wait and the runner has not polled for a minute; start it with make orchestrator-runner";
  const HOOKS_RESTART = "Restart these Claude sessions: busy for 10 minutes without one hook report, they run without the managed hooks (requirement 281).";
  const DEAF_RESTART = "Restart the radio listener of these idle sessions: no listener beat for 3 minutes, so no call wakes them (requirement 281).";
  const LEGEND = [["direct", "Post / Call"], ["broadcast", "Newsletter / Broadcast"], ["alarm", "Mayday / Pan-Pan"], ["security", "Sécurité"], ["grant", "Queue grant"]];
  const TO_ALL = [["newsletter", "Newsletter"], ["broadcast", "Broadcast"], ["pan-pan", "Pan-Pan"], ["security", "Sécurité"], ["mayday", "Mayday"]];
  const TO_ONE = [["post", "Post"], ["call", "Call"]];
  const STATUS = {
    running: ["running", "ok"], queued: ["waiting", "info"], blocked: ["blocked", "bad"], stale: ["stale", "warn"], pending: ["open", "warn"], done: ["done", "neutral"], stopped: ["stopped", "neutral"],
    approved: ["approved", "ok"], rejected: ["denied", "bad"], allowed: ["granted", "ok"], denied: ["declined", "bad"], expired: ["expired", "neutral"], terminal: ["answered in Claude", "neutral"], claude: ["open in Claude", "info"], ended: ["session ended", "neutral"], decided: ["decided", "ok"], failed: ["failed", "bad"], refused: ["refused", "bad"],
    withdrawn: ["withdrawn", "neutral"],
  };
  const IN_CLAUDE_HINT = "Open in Claude: answer it there";
  const SECTIONS = {staged: "Staged", unstaged: "Not staged", untracked: "Untracked", commits: "Commits"};
  const FILE_STATUS = {added: ["A", "ok"], deleted: ["D", "bad"], modified: ["M", "info"], renamed: ["R", "violet"], copied: ["C", "violet"], untracked: ["U", "warn"]};
  const SIGNS = {add: "+", del: "-", ctx: " ", meta: " "};
  const NODE_KINDS = {operator: "Operator", chair: "Chair", session: "Session", subagent: "Subagent", person: "Principal"};
  const RADIUS = {operator: 30, chair: 22, session: 15, subagent: 6, person: 15};
  const RINGS = [150, 300];
  const MOVE = 2000;
  const RELAYOUT = 60000;
  const SESSION_ID = /^[A-Za-z0-9_-]{1,128}$/;
  const STORE = {
    views: "kvb-orchestrator.views",
    status: "kvb-orchestrator.status",
    comments: "kvb-orchestrator.match-comments",
    peeks: "kvb-orchestrator.match-peeks",
    homePeeks: "kvb-orchestrator.match-home-peeks",
    wide: "kvb-orchestrator.match-wide",
    full: "kvb-orchestrator.match-full",
    dropped: "kvb-orchestrator.match-dropped",
    handed: "kvb-orchestrator.match-handed",
    hiddenCards: "kvb-orchestrator.match-hidden-cards",
    sent: "kvb-orchestrator.radio-sent",
    answers: "kvb-orchestrator.answers",
    forgotten: "kvb-orchestrator.answers-forgotten",
    githubRead: "kvb-orchestrator.github-read",
    signedHunks: "kvb-orchestrator.signed-hunks",
    motion: "kvb-orchestrator.motion",
    motionHint: "kvb-orchestrator.motion-hint",
    stopped: "kvb-orchestrator.hub-stopped",
    drafts: "kvb-orchestrator.drafts",
    cloudFolded: "kvb-orchestrator.cloud-folded",
    cloudShown: "kvb-orchestrator.cloud-shown",
    boardFold: "kvb-orchestrator.board-fold",
    boardHelpers: "kvb-orchestrator.board-helpers",
  };
  const PRESENCE = {
    working: ["Working", "bi-gear-fill", "info"],
    alive: ["Alive", "bi-heart-pulse-fill", "ok"],
    sleeping: ["Sleeping", "bi-moon-stars-fill", "violet"],
    suspending: ["Suspending", "bi-hourglass-split", "warn"],
    unreachable: ["Unreachable", "bi-wifi-off", "bad"],
    dead: ["Dead", "bi-x-octagon-fill", "bad"],
  };
  const SOUND_KINDS = [["mayday", "MAYDAY / PAN-PAN"], ["review", "Reviews, asks, decisions"], ["direct", "Post and calls to you"], ["radio", "All radio"]];
  const SPEECH_QUEUE = 20;
  const SPEECH_QUIET = 60000;
  const FORGET_MINUTES = [1, 60];
  const LIVE_GAP = 30;
  const SOUND_SLACK = 2;
  const STATE_TIMEOUT = 15000;
  const THEME_CHOICES = [["sky", "Sky (follows the light outside)"], ["light", "Always light"], ["dark", "Always dark"], ["custom", "Custom colors"]];
  const COLOR_FIELDS = [["top", "Sky at the top"], ["bottom", "Sky at the horizon"], ["accent", "Accent"]];
  const CHANNEL_CHOICES = [["browser", "Desktop notifications when the browser allows them"], ["sounds", "Sound tones"], ["aloud", "Read radio aloud"], ["title", "Waiting count in the tab title"]];
  const STAGE_LABELS = {night: "Night", astronomical: "Astronomical twilight", nautical: "Nautical twilight", civil: "Civil twilight", golden: "Golden hour", day: "Day"};
  const WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
  const COMPASS = [["N", "North"], ["NE", "Northeast"], ["E", "East"], ["SE", "Southeast"], ["S", "South"], ["SW", "Southwest"], ["W", "West"], ["NW", "Northwest"]];
  const SUBS_TTL = 60000;
  const TURN = 10;
  const ZOOM = 1.2;
  const GLIDE = 320;
  const SAVE_DELAY = 700;
  const CALM = [1, 9 / 8, 5 / 4, 3 / 2, 5 / 3, 2];
  const TENSE = [1, 16 / 15, 6 / 5, 45 / 32, 3 / 2, 8 / 5];
  const BASE = 110;
  const FADE = 3000;
  const DUCK = 0.2;
  const TONES = {
    mayday: [[880, 0, 0.18], [660, 0.22, 0.18], [880, 0.44, 0.18], [660, 0.66, 0.18], [880, 0.88, 0.32]],
    review: [[660, 0, 0.14], [990, 0.16, 0.24]],
    direct: [[740, 0, 0.2]],
    radio: [[520, 0, 0.07]],
  };
  const systemCalm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const calm = {get matches() { return systemCalm.matches && stored(STORE.motion, "system") !== "always"; }};
  const MOTION_STEPS = [
    "GNOME: Settings → Accessibility → Seeing → Reduce Animation off (gsettings set org.gnome.desktop.a11y.interface reduced-motion no-preference)",
    "Chrome, Chromium, Brave, Vivaldi: DevTools → ⋮ → More tools → Rendering → Emulate CSS media feature prefers-reduced-motion → No emulation; and no --force-prefers-reduced-motion in the start command",
    "Firefox: about:config → ui.prefersReducedMotion → delete it or set it to 0",
    "Then reload this tab. Or keep the browser as it is and switch the hub's animations on under Settings → Ambience.",
  ];
  const syncCalm = () => document.documentElement.classList.toggle("calm", calm.matches);
  const relative = new Intl.RelativeTimeFormat("en", {numeric: "auto"});
  const absolute = new Intl.DateTimeFormat("en-GB", {dateStyle: "medium", timeStyle: "short"});
  const clock = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
