#!/bin/bash
# Box only: a build with planted faults, and what they may cost (F2, F4). faults.sh WSS-URL TOKEN-FILE
set -e
to=$(mktemp -d)
trap 'rm -rf "$to"' EXIT
cp -r app pkg spec lab tools workspace.blood package.lock "$to"/
python3 app/tests/faults.py "$to/app"
(cd "$to" && tools/blood build --release rosfs.main -o rosfs)
sudo ROSFS="$to/rosfs" python3 -uB app/tests/two.py "$1" "$2" faulty stuck hopeless
