#!/usr/bin/env bash
# Param: DEFAULT, the default branch. Run in a full checkout of the pushed commit.
set -euo pipefail

quality="github:infinito-nexus/quality/89811de3381392567f27a23608263db14bf11558"
work="$RUNNER_TEMP/script-review"
programs="$work/programs"
repo="$PWD"

mapfile -t locked < <(git for-each-ref --format='%(refname)' "refs/remotes/origin/$DEFAULT" refs/remotes/origin/release/)
base=$(git merge-base HEAD "${locked[@]}")

mkdir -p "$programs"
cp -r skills/kvb-check-security/scripts "$work/scripts"
cp .github/script-review.pem .github/scripts/launch.py "$work/"
cd "$work"

python3 -I -m venv scanner
scanner/bin/pip install --quiet --require-hashes --requirement scripts/cloud/medusa.txt
nix build "$quality#tools" --out-link linters
mapfile -t more < <(nix build --no-link --print-out-paths --inputs-from "$quality" nixpkgs#bandit nixpkgs#yamllint "nixpkgs#libxml2^bin")

{ echo "#!$work/scanner/bin/python -I"; cat launch.py; } > "$programs/medusa"
chmod +x "$programs/medusa"
ln -s "$work"/linters/bin/{gitleaks,hadolint,semgrep,shellcheck,trivy} "$programs/"
for folder in "${more[@]}"; do
  ln -s "$folder"/bin/* "$programs/"
done
ln -s "$(command -v git)" "$(command -v openssl)" "$(command -v docker)" "$(command -v python3)" /usr/libexec/docker/cli-plugins/docker-compose "$programs/"
ln -s "$(command -v python3)" "$programs/python"

if ! PATH="$programs" python3 scripts/answer.py lock --repo "$repo" --base "$base" --certificate script-review.pem --out "$RUNNER_TEMP/script-review.cms" > scan.log 2>&1; then
  echo >> scan.log
  truncate --size=%1M scan.log
  openssl cms -encrypt -binary -aes-256-gcm -outform DER -recip script-review.pem -keyopt rsa_padding_mode:oaep -in scan.log -out "$RUNNER_TEMP/script-review-log.cms"
  echo "::error::The script review did not run to its end. The laptop runs it instead."
  exit 1
fi
