const ChannelWays = require(process.argv[2]);
const channel = {transports: ["radio", "matrix", "mail"], reach: [
  {id: "Ada", name: "Ada", ends: {radio: "Ada"}},
  {id: "p1", name: "Alice", ends: {matrix: "@alice:hs.test", mail: "alice@example.org"}},
]};
console.log(JSON.stringify({
  shown: ChannelWays.note(channel), signed: ChannelWays.toSign(channel), nobody: ChannelWays.toSign({...channel, reach: []}),
  refused: [{text: "a"}, {text: "a", voice: "", upload: ""}, {text: "a", voice: "v1"}, {text: "a", upload: "u1"}].map((message) => ChannelWays.refusal(message) !== ""),
  handed: [[channel, true], [{transports: ["radio"]}, true], [channel, false]].map(([to, ok]) => ChannelWays.handed(to, {sent: 1, unreached: [], ok}).state),
}));
