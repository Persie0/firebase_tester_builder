#!/usr/bin/env bash
# Run from the selected web project with npm ci already installed.
set -euo pipefail
if [[ "${1:-}" == generated ]]; then
  npm run build
  if [[ ! -d android ]]; then npx --no-install cap add android; fi
  npx --no-install cap sync android
  test -f android/gradlew
elif node -e 'process.exit(/(?:^|&&)\s*(?:npx\s+)?cap sync\s*$/.test(require("./package.json").scripts?.mobile || "") ? 0 : 1)'; then
  npm run mobile -- android
elif node -e 'process.exit(require("./package.json").scripts?.["build:native"] ? 0 : 1)'; then
  npm run build:native
  npx --no-install cap sync android
else
  npm run build
  npx --no-install cap sync android
fi
test -s android/app/src/main/assets/public/index.html
