#!/bin/bash
# Box only: a build with planted faults, and what they may cost (F2, F4). faults.sh [TEST...]
set -e
to=$(mktemp -d)
# Also when a test was killed: a fault that stays planted would end the next one.
trap 'rm -rf "$to"; sudo rm -f /run/rosfs-fault-*' EXIT
cp -r app pkg spec lab tools workspace.blood package.lock "$to"/
python3 app/tests/faults.py "$to/app"
(cd "$to" && tools/blood build --release rosfs.main -o rosfs && tools/blood build --release rosfs_serve.main -o serve)
sudo timeout 600 env ROSFS="$to/rosfs" ROSFS_SERVE="$to/serve" python3 -uB app/tests/two.py local ${@:-faulty woken stuck late lost hopeless}
