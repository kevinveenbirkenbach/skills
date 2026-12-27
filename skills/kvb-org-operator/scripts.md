# Operator scripts

```bash
operator.py add <slug> --script <name> [--param KEY=VALUE ...] [--reason "<why>"]
```

A step the operator scripts folder covers (`operator-scripts/manifest.json`
of the skills repo, sudo ones included) is never a free command: add it with
`--script <name> --param KEY=VALUE`. The row stores the exact argv the hub
runner runs, and the hub runs it from a card with the operator's passkey; a
`--command` naming a manifest script is refused. A script the installed
manifest does not hold yet shows "not installed yet" until the install.

A new root step becomes a script there with its manifest entry, reviewed in
its commit and installed by a later `--script install` card.
