#!/usr/bin/env bash
# Optional automated script runner (standard archiso kernel param: script=<url>)
set -euo pipefail

script_cmdline() {
    local param
    for param in $(</proc/cmdline); do
        case "${param}" in
            script=*)
                echo "${param#*=}"
                return 0
                ;;
        esac
    done
}

automated_script() {
    local script
    script="$(script_cmdline || true)"
    if [[ -n "${script}" && ! -x /tmp/startup_script ]]; then
        if [[ "${script}" =~ ^((http|https|ftp|tftp)://) ]]; then
            curl -fsSL --retry 5 "${script}" -o /tmp/startup_script
            chmod +x /tmp/startup_script
            /tmp/startup_script
        fi
    fi
}

if [[ "$(tty)" == "/dev/tty1" ]]; then
    automated_script
fi
