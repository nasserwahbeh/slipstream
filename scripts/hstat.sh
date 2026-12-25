#!/bin/bash
# Show how far a layout run is: hstat.sh <tag> [command to run inside /w instead]
. "$(dirname "$0")/image.sh"
docker run --rm -v "ss_${1:?tag}:/w" -w /w $IMG bash -c "${2:-cat rc 2>/dev/null; tail -n 14 log.txt | cut -c1-220; ls -t runs/wokwi | head -n 3}"
