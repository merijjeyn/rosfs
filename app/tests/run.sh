#!/bin/bash
# Box only: builds the mount and a server, and runs two.py on them. run.sh [TEST...]
# Without a name also some of them as on an old Linux, where each file is asked for twice, and restored.py.
set -e
tools/blood build --release rosfs.main -o out/rosfs > /dev/null
tools/blood build --release rosfs_serve.main -o out/rosfs_serve > /dev/null
sudo ${OLD:+OLD=1} timeout 700 python3 -uB app/tests/two.py local "$@"
[ $# -gt 0 ] || sudo OLD=1 timeout 300 python3 -uB app/tests/two.py local twice raced past killed overdue
[ $# -gt 0 ] || sudo timeout 300 python3 -uB app/tests/restored.py
