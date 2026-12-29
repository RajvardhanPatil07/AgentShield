#!/bin/bash

cd -- "$(dirname -- "$0")" || exit 1

for python in python3 python3.12 python3.11; do
    if command -v "$python" >/dev/null 2>&1 &&
        "$python" -E -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        "$python" -E start.py "$@"
        status=$?
        if [[ $status -ne 0 && -t 0 ]]; then
            read -r -p "Press Enter to close this window. "
        fi
        exit "$status"
    fi
done

echo "Install Python 3.11 or newer from https://www.python.org/downloads/ and reopen AgentShield." >&2
if [[ -t 0 ]]; then
    read -r -p "Press Enter to close this window. "
fi
exit 1
