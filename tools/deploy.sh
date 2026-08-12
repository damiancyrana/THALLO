#!/bin/zsh
# Copy src/ onto the Pico and reset it.
#
# Usage:  tools/deploy.sh [port]
# The port defaults to the first /dev/cu.usbmodem* found.
#
# mpremote is run through `uvx`, so nothing has to be installed permanently.

set -e

ROOT="${0:A:h:h}"
SRC="$ROOT/src"

PORT="${1:-$(ls /dev/cu.usbmodem* 2>/dev/null | head -1)}"
if [ -z "$PORT" ]; then
  echo "ERROR: no /dev/cu.usbmodem* found - is the board connected and running MicroPython?"
  exit 1
fi
echo "port: $PORT"

# Chain the copies into a single mpremote invocation: opening the port costs
# about a second, and paying that per file adds up fast.
ARGS=(connect "$PORT")
for f in "$SRC"/*.py; do
  ARGS+=(+ cp "$f" ":$(basename $f)")
done
ARGS+=(+ reset)

uvx mpremote "${ARGS[@]}"
echo "deployed $(ls -1 $SRC/*.py | wc -l | tr -d ' ') files, board reset"
