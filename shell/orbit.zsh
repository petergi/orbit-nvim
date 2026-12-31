# Source after adding Orbit to PATH. The picker never changes the parent shell.
function nvims {
  command orbit pick "$@"
}

# Opt in before sourcing to let the plain nvim command follow Orbit defaults.
if [[ ${ORBIT_ROUTE_NVIM:-0} == 1 ]]; then
  function nvim {
    if (( ${+NVIM_APPNAME} )) || (( ! ${+commands[orbit]} )); then
      command nvim "$@"
    else
      command orbit launch @default "$@"
    fi
  }
fi
