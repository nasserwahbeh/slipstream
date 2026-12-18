#!/bin/bash
# show the state of a docker hardening run: hstat.sh <tag> [command run inside /w]
MSYS_NO_PATHCONV=1 docker run --rm -v ss_$1:/w -w /w ghcr.io/librelane/librelane:3.1.0rc1 bash -c "${2:-cat rc 2>/dev/null; tail -n 14 log.txt | cut -c1-220; ls -t runs/wokwi | head -n 3}"
