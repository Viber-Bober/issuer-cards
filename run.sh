#!/bin/sh
# One command: screen, 20 cards, one issuer card, search test.
cd "$(dirname "$0")" && exec python3 -B invest.py all "$@"
