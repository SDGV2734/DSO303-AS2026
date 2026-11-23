#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
exec python3 labs/lab-13-cloudwatch-xray/monitor.py thresholds
