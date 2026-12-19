# 67-OS Live ISO root bashrc
export PS1='\[\e[1;36m\][\u@67-os \W]#\[\e[0m\] '
export EDITOR=nano

if [[ -f /usr/share/bash-completion/bash_completion ]]; then
    source /usr/share/bash-completion/bash_completion
fi
