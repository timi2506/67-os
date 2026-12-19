# Bash completion for 67-apt (apt / apt-get)

_apt67_complete() {
    local cur prev commands
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    commands="update upgrade full-upgrade dist-upgrade install reinstall remove purge autoremove search show list policy depends rdepends hold unhold clean autoclean download edit-sources history doctor help version"

    if [[ ${COMP_CWORD} -eq 1 ]]; then
        COMPREPLY=( $(compgen -W "${commands}" -- "${cur}") )
        return 0
    fi

    case "${COMP_WORDS[1]}" in
        install|reinstall|show|policy|depends|rdepends|download)
            if command -v pacman >/dev/null 2>&1; then
                COMPREPLY=( $(compgen -W "$(pacman -Slq 2>/dev/null)" -- "${cur}") )
            fi
            ;;
        remove|purge|hold|unhold)
            if command -v pacman >/dev/null 2>&1; then
                COMPREPLY=( $(compgen -W "$(pacman -Qq 2>/dev/null)" -- "${cur}") )
            fi
            ;;
        list)
            COMPREPLY=( $(compgen -W "--installed --upgradable" -- "${cur}") )
            ;;
    esac
}

complete -F _apt67_complete apt apt-get
