#!/usr/bin/env bash
set -euo pipefail

repo_root="$(CDPATH= cd -- "$(dirname "$0")/../../.." && pwd)"
release_script="$repo_root/Packaging/release.sh"
live_gate="$repo_root/Packaging/validate-live-map-catalog.sh"
swift_ci="$repo_root/.github/workflows/swift-ci.yml"
deploy_workflow="$repo_root/.github/workflows/deploy-catalog-api.yml"
monitor_workflow="$repo_root/.github/workflows/map-catalog-contract.yml"

[[ -x "$live_gate" ]]
[[ -x "$repo_root/Packaging/validate-released-map-catalog.sh" ]]
grep -Fq 'https://api.terento.app/maps/catalog-v4.json' "$live_gate"
grep -Fq 'https://api.terento.app/maps/catalog-v5.json' "$live_gate"
grep -Fq 'v5 catalog must not expose providers unknown to 1.1.0 clients' "$live_gate"
grep -Fq 'https://api.terento.app/maps/catalog-v6.json' "$live_gate"
grep -Fq 'v6 catalog must not expose providers unknown to 1.3.0 clients or Lucky Maps' "$live_gate"
grep -Fq 'https://api.terento.app/maps/catalog-v7.json' "$live_gate"
grep -Fq 'v7 catalog must not expose providers unknown to 1.3.1 clients' "$live_gate"
grep -Fq 'https://api.terento.app/maps/catalog-v8.json' "$live_gate"
grep -Fq 'v8 catalog must not expose providers unknown to 1.4.0 clients' "$live_gate"
grep -Fq 'v3 catalog must not expose providers unknown to beta.11 clients' "$live_gate"
if ! grep -Fq 'node_bin="${TERENTO_NODE_BIN:-}"' "$release_script" \
    || ! grep -Fq 'command -v node || command -v nodejs' "$release_script" \
    || ! grep -Fq 'export TERENTO_NODE_BIN="$node_bin"' "$release_script"; then
    echo "FAIL: release script does not resolve and export the shared Node.js runtime" >&2
    exit 1
fi
grep -Fq 'require_command python3' "$release_script"
grep -Fq 'Packaging/validate-live-map-catalog.sh' "$swift_ci"
grep -Fq 'startsWith(github.ref, '\''refs/tags/v'\'')' "$swift_ci"
grep -Fq 'verify-release-client-contract:' "$deploy_workflow"
grep -Fq 'needs: [deploy, catalog-contract-scope]' "$deploy_workflow"
grep -Fq "needs.catalog-contract-scope.outputs.required == 'true'" "$deploy_workflow"
grep -Fq 'Packaging/validate-released-map-catalog.sh' "$deploy_workflow"
grep -Fq 'schedule:' "$monitor_workflow"
grep -Fq 'workflow_dispatch:' "$monitor_workflow"
grep -Fq 'Packaging/validate-released-map-catalog.sh' "$monitor_workflow"
# The catalog checks decode data only, so they never wait for a macOS runner.
if grep -Eq 'runs-on:.*macos' "$monitor_workflow" "$deploy_workflow"; then
    echo "FAIL: catalog monitoring and deployment checks must run on Linux" >&2
    exit 1
fi
for stand_in in swiftc CryptoKit.swift Darwin.swift os.swift module.modulemap openssl.h; do
    [[ -f "$repo_root/scripts/linux-swift/$stand_in" ]]
done

python3 - "$release_script" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text(encoding="utf-8")
gate = source.index('run_logged "live-map-catalog-contract"')
build = source.index('if ! xcodebuild', gate)
assert gate < build, "live catalog gate must run before the release app build"
PY

echo "PASS: release, deploy, and scheduled live-catalog client contract gates"
