#!/bin/sh
# Sample program for the tests of Package Smoke Test. Needs its data file to convert.
data="$(dirname "$(readlink -f "$0")")/@DATA@"
case "$1" in
    --version) echo "demo @VERSION@" ;;
    --help) echo "usage: demo convert INPUT OUTPUT"; exit @HELP_CODE@ ;;
    convert)
        test -f "$data" || { echo "demo: cannot open $data" >&2; exit 1; }
        { cat "$data" && cat "$2"; } > "$3" ;;
    settings) mkdir -p "$HOME/.config/demo" && echo x > "$HOME/.config/demo/settings" ;;
    hang) echo started; sleep 600 ;;
    background) sleep 600 > /dev/null 2>&1 & ;;
    command) printf '::error::fake\n<img src=x onerror=1>|`\n\033[31mred\n'; exit 1 ;;
    env) env ;;
    *) echo "demo: unknown command '$1'" >&2; exit 2 ;;
esac
