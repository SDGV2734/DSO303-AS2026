#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source configs/course.env
exec python3 labs/lab-13-cloudwatch-xray/monitor.py dashboard-json
