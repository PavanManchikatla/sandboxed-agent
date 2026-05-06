#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
docker build -t sandboxed-agent:latest -f "$HERE/docker/sandbox.Dockerfile" "$HERE/docker"
