# Interactive Bash entry point; keep the SRT executable available to scripts.
srt() {
    if [[ ${1-} == freehand ]]; then
        shift
        case ${1-} in
            ''|--resume) "$HOME/.local/bin/freehand-srt" --review gpt-6.2-sol "$@" ;;
            *) "$HOME/.local/bin/freehand-srt" "$@" ;;
        esac
    elif [[ ${1-} == pi ]]; then
        "$HOME/.local/bin/freehand-srt" "$@"
    else
        command srt "$@"
    fi
}
