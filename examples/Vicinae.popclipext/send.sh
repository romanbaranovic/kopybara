#!/bin/sh
# The search field has one line, so line breaks and repeated spaces become one space
PATH="$HOME/.local/bin:$PATH"
QUERY=$(printf '%s' "$POPCLIP_TEXT" | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//')
exec vicinae open --query="$QUERY"
