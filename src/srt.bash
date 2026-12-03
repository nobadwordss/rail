# Interactive Bash entry point; keep the SRT executable available to scripts.
srt() {
    if [[ ${1-} == freehand ]]; then
        shift
        "$HOME/.local/bin/freehand-srt" "$@"
    elif [[ ${1-} == pi ]]; then
        "$HOME/.local/bin/freehand-srt" "$@"
    else
        command srt "$@"
    fi
}
