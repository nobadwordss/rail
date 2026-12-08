# Interactive Bash compatibility for Pi and the upstream SRT executable.
srt() {
    case ${1-} in
        freehand)
            printf '%s\n' 'Use rail freehand. The old srt freehand entry was removed.' >&2
            return 2
            ;;
        pi) "$HOME/.local/bin/rail" "$@" ;;
        *) command srt "$@" ;;
    esac
}
