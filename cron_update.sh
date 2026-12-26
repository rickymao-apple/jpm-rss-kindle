#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p data
if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi
set -- --new-only --max "${MAX_ARTICLES:-30}"
if [ "${SEND_KINDLE:-0}" = 1 ]; then set -- "$@" --send; fi
if [ "${TRANSLATE:-1}" = 0 ]; then set -- "$@" --no-translate; fi
exec ./update.sh "$@"
