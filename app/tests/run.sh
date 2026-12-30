#!/bin/bash
# Box only: builds the mount and a server, and runs two.py on them. run.sh [TEST...]
set -e
tools/blood build --release rosfs.main -o out/rosfs > /dev/null
tools/blood build --release rosfs_serve.main -o out/rosfs_serve > /dev/null
sudo timeout 700 python3 -uB app/tests/two.py local "$@"
