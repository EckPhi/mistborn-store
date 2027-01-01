[ -r /run/ai-workspace/environment.sh ] && . /run/ai-workspace/environment.sh
case $- in
  *i*) if [ -n "${BASH_VERSION:-}" ] && [ -z "${AIW_SHELL_STARTED:-}" ] && grep -qs '"shell": "zsh"' /run/ai-workspace/settings.json; then
    export AIW_SHELL_STARTED=1 SHELL=/usr/bin/zsh
    exec zsh -l
  fi ;;
esac
