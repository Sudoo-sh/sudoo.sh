# shellcheck shell=bash
# The start file of the terminal in an instance of another framework than the default one (webshell/welcome.py): what
# bash reads instead of ~/.bashrc. As welcome.bash, but it knows no application: what runs, the folder of the code and
# the commands worth knowing come from the framework, in variables of the process:
#
#     SUDOO_INSTANCE  SUDOO_STAGE  SUDOO_RUNS ("ERPNext 16")  SUDOO_CODE  SUDOO_HELP (a command, a tab, what it does)

exec 9<&- # the descriptor this file came through
unset SUDOO_RC
# shellcheck disable=SC1091
[ -r /etc/bash.bashrc ] && . /etc/bash.bashrc
export NVM_SYMLINK_CURRENT=false # else nvm, where ~/.bashrc loads it, makes a link anew: the image is read-only
# shellcheck disable=SC1091
[ -r "$HOME/.bashrc" ] && . "$HOME/.bashrc"

export HOSTNAME="${SUDOO_INSTANCE:-$HOSTNAME}"
hostname() {
    if [ $# -eq 0 ]; then printf '%s\n' "$HOSTNAME"; else command hostname "$@"; fi
}

SUDOO_CODE="${SUDOO_CODE:-$PWD}"
cd() {
    if [ $# -eq 0 ]; then builtin cd -- "$SUDOO_CODE" || return; else builtin cd "$@" || return; fi
}

_sudoo_colour=1
if [ -n "${NO_COLOR-}" ] || [ "${TERM-}" = dumb ]; then _sudoo_colour=0; fi
_sudoo_truecolour=0
case "${COLORTERM-}" in truecolor | 24bit) _sudoo_truecolour=1 ;; esac
case "${SUDOO_STAGE-}" in
    production) _sudoo_stage_sgr='1;31' ;;
    staging) _sudoo_stage_sgr='1;33' ;;
    *) _sudoo_stage_sgr='1;32' ;;
esac
_sudoo_paint() {
    if [ "$_sudoo_colour" = 1 ]; then printf '\033[%sm%s\033[0m' "$1" "$2"; else printf '%s' "$2"; fi
}

sudoo-help() {
    local command does
    printf '%s\n' "$(_sudoo_paint 1 "Useful commands")"
    while IFS=$'\t' read -r command does; do
        [ -n "$command" ] && printf '  %s\n      %s\n' "$(_sudoo_paint '38;5;181' "$command")" "$does"
    done <<<"${SUDOO_HELP-}"
    printf '  %s\n      %s\n' "$(_sudoo_paint '38;5;181' sudoo-help)" "Show this list again"
    printf '  Logs, restarts and backups are in the panel, in this instance'"'"'s tabs.\n'
}

_sudoo_where() {
    case "$PWD" in
        "$SUDOO_CODE") _sudoo_folder='~' ;;
        "$SUDOO_CODE"/*) _sudoo_folder="~/${PWD#"$SUDOO_CODE"/}" ;;
        *) _sudoo_folder=$PWD ;;
    esac
}
PROMPT_COMMAND=_sudoo_where
_sudoo_where
_sudoo_label="${SUDOO_INSTANCE-} [${SUDOO_STAGE:-development}]"
if [ "$_sudoo_colour" = 1 ]; then
    PS1='\[\033['"$_sudoo_stage_sgr"'m\]${_sudoo_label}\[\033[0;1m\]:${_sudoo_folder}\$\[\033[0m\] '
else
    PS1='${_sudoo_label}:${_sudoo_folder}\$ '
fi

# @BANNER@

_sudoo_welcome() {
    local size line
    size=$(stty size 2>/dev/null) && size=${size#* } || size=""
    case "$size" in '' | 0 | *[!0-9]*) size=80 ;; esac
    if [ "$size" -lt "$_sudoo_banner_width" ]; then
        printf '%s\n' "$(_sudoo_paint '1;38;5;96' 'SUDOO.SH')"
    elif [ "$_sudoo_colour" = 0 ]; then
        for line in "${_sudoo_banner_plain[@]}"; do printf '%s\n' "$line"; done
    elif [ "$_sudoo_truecolour" = 1 ]; then
        for line in "${_sudoo_banner_24[@]}"; do printf '%s\n' "$line"; done
    else
        for line in "${_sudoo_banner_256[@]}"; do printf '%s\n' "$line"; done
    fi
    printf '\nYou are connected to the %s instance %s\n' \
        "$(_sudoo_paint "$_sudoo_stage_sgr" "${SUDOO_STAGE:-development}")" \
        "$(_sudoo_paint "$_sudoo_stage_sgr" "${SUDOO_INSTANCE-}")"
    if [ -n "${SUDOO_RUNS-}" ]; then printf 'running %s\n' "$SUDOO_RUNS"; fi
    if [ "${SUDOO_STAGE-}" = production ]; then
        printf '%s\n' "$(_sudoo_paint '1;31' "This is production: changes affect live users.")"
    fi
    printf 'The code cannot be changed here: change it in its repository.\n\n'
    sudoo-help
    printf '\n'
}
case $- in
    *i*) _sudoo_welcome ;;
esac
