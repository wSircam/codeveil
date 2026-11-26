#!/bin/bash
# Opens codeveil in Terminal: close the window (or press Ctrl+C) to stop it.
cd "$(dirname "$0")" || exit 1
exec ./codeveil
