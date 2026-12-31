# Define sections=(name:Heading ...) and one check_<name> function per section.
# Each check calls good, note or bad. A report with any failures returns 1.

# Each result occupies one line with exactly two field separators.
_lyra_result() {
  local REPLY what
  lyra_text "$2"
  what=${REPLY//|/│}
  lyra_text "${3:-}"
  print -r -- "$1|$what|${REPLY//|/│}"
}
good() { _lyra_result ok "$1"; }
note() { _lyra_result note "$@"; }
bad() { _lyra_result bad "$@"; }
has() { whence -- "$1" >/dev/null 2>&1; }

# Limit a single external program. Keep the public helper name for existing users.
# Perl supplies setsid and alarm even on systems without a timeout command.
limit() {
  [[ $# -ge 2 && $1 == <1-86400> && -n $2 ]] || return 2
  command perl -MPOSIX -e '
    defined setsid() or exit 126;
    alarm shift;
    exec { $ARGV[0] } @ARGV or exit 127;
  ' -- "$@" </dev/null
}

# Workers run in their own shells. A failed or silent check is never a pass.
_lyra_collect() {
  local file=$1 heading=$2 row result what fix REPLY
  local -a details
  integer valid=0 invalid=0
  while IFS= read -r row || [[ -n $row ]]; do
    if [[ $row != (ok|note|bad)'|'[^\|]##'|'[^\|]# ]]; then
      invalid=1
      continue
    fi
    result=${row%%\|*}
    row=${row#*\|}
    lyra_text "${row%%\|*}"; what=$REPLY
    lyra_text "${row#*\|}"; fix=$REPLY
    (( ++valid ))
    case $result in
      ok)
        (( ++nok ))
        [[ $brief == true ]] && continue
        details+=("    $green✓$off $what") ;;
      note)
        (( ++nnote ))
        details+=("    $yellow!$off $what") ;;
      bad)
        (( ++nbad ))
        details+=("    $red✗ $what$off") ;;
    esac
    [[ -n $fix ]] && details+=("      $dim→ $fix$off")
  done < "$file"
  if (( ! valid || invalid || $3 != 0 )); then
    (( ++nbad ))
    details+=("    $red✗ Check failed or returned incomplete results.$off")
  fi
  if (( ${#details} )); then
    lyra_text "$heading"
    lines+=("  $bold$cyan$REPLY$off" "${details[@]}" "")
  fi
  return 0
}

# Read exactly one byte from the descriptor we polled. A partial UTF-8
# character must not stall the spinner while it waits for another key.
_lyra_progress_key() {
  setopt localoptions nomultibyte
  local key
  if ! read -r -u 0 -k 1 key || [[ $key == (q|$'\C-c') ]]; then
    interrupted=1
  fi
}

_lyra_progress() {
  local -a spinner=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏) reply
  local pid saved='' hint=''
  integer turn=0 finished hidden=0
  {
    if [[ -t 0 ]]; then
      saved=$(command stty -g) && [[ -n $saved ]] || return 1
      command stty -echo -icanon min 1 time 0 || return 1
      hint='  q cancel'
    fi
    if [[ ${TERM:-} != dumb ]]; then
      hidden=1
      print -rn -- $'\e[?25l' || return 1
    elif [[ -n $hint ]]; then
      print -r -- "Checking$hint" || return 1
    fi
    while (( ! interrupted )); do
      finished=0
      for pid in "${pids[@]}"; do
        kill -0 "$pid" 2>/dev/null || (( ++finished ))
      done
      (( finished == ${#pids} )) && break
      if (( hidden )); then
        turn=$((turn % ${#spinner} + 1))
        bar "$finished" "${#pids}" 24
        print -rn -- $'\r'"  $cyan$spinner[turn]$off Checking  $REPLY  $finished of ${#pids}$hint"$'\e[K' || return 1
      fi
      if [[ -n $hint ]]; then
        zselect -t 8 -r 0 && _lyra_progress_key
      else
        zselect -t 8 || :
      fi
    done
    return 0
  } always {
    # Restore the display before waiting for workers to wind down.
    if (( hidden )); then print -rn -- $'\r\e[K\e[?25h'; fi
    if [[ -n $saved ]]; then command stty "$saved" || return 1; fi
  }
}

_lyra_stop_workers() {
  local -a pending alive reply
  local pid
  integer attempt
  for pid in "${pids[@]}"; do
    [[ -n $pid ]] || continue
    kill -TERM "$pid" 2>/dev/null
    pending+=("$pid")
  done
  # Share 250 ms for TERM across the workers, then allow another 100 ms
  # to reap those that needed KILL. Only wait after a worker has stopped.
  for ((attempt=0; attempt<=7 && ${#pending}; ++attempt)); do
    alive=()
    for pid in "${pending[@]}"; do
      if kill -0 "$pid" 2>/dev/null; then
        (( attempt == 5 )) && kill -KILL "$pid" 2>/dev/null
        alive+=("$pid")
      else
        wait "$pid" 2>/dev/null
      fi
    done
    pending=("${alive[@]}")
    if (( ${#pending} && attempt < 7 )); then zselect -t 5 || :; fi
  done
}

run_report() {
  emulate -L zsh
  setopt localtraps extendedglob nobgnice
  local section id dir line REPLY brief=${brief-false}
  local -a pids files lines frame
  local -A seen
  integer i rc interrupted=0 nok=0 nbad=0 nnote=0
  [[ $brief == (true|false) && -n ${sections[1]:-} ]] || return 2
  for section in "${sections[@]}"; do
    id=${section%%:*}
    if [[ $section != [A-Za-z_][A-Za-z0-9_]#:?* || -n ${seen[$id]-} ]] ||
       ! _lyra_function "check_$id"; then
      print -ru2 -- 'Each section needs a unique identifier, heading and check function.'
      return 2
    fi
    seen[$id]=1
  done

  # Only this invocation owns these files. Section names never become paths.
  local base=${TMPDIR:-/tmp}
  trap 'interrupted=1' INT TERM HUP PIPE
  dir=$(command mktemp -d "${base:a}/lyra.XXXXXXXX") || return 1
  local -r workspace=$dir
  {
    for ((i=1; i<=${#sections}; ++i)); do
      (( interrupted )) && return 130
      files+=("$workspace/$i")
      "check_${sections[i]%%:*}" </dev/null >"$files[i]" 2>/dev/null &
      pids+=("$!")
    done
    if [[ -t 1 ]]; then _lyra_progress || return 1; fi
    for ((i=1; i<=${#pids}; ++i)); do
      (( interrupted )) && return 130
      rc=0
      wait "$pids[i]" || rc=$?
      (( interrupted )) && return 130
      pids[i]=''
      [[ -f $files[i] && -r $files[i] ]] || return 1
      _lyra_collect "$files[i]" "${sections[i]#*:}" "$rc" || return 1
    done
  } always {
    _lyra_stop_workers
    (( ${#files} )) && command rm -f -- "${files[@]}"
    command rmdir -- "$workspace" || return 1
  }

  measure 72
  if (( nbad )); then line="$red✗$off ${bold}Some things need fixing$off"
  elif (( nnote )); then line="$green✓$off ${bold}Everything works$off, with a few notes"
  else line="$green✓$off ${bold}Everything works$off"; fi
  lyra_text "$1"
  box_top "$REPLY" ""
  box_row
  box_row "  $line"
  box_row "  $green✓$off $nok passed   $red✗$off $nbad to fix   $yellow!$off $nnote to know about"
  box_row
  box_bottom
  print
  print_frame
  print
  (( ${#lines} )) && print -rl -- "${lines[@]}"
  (( nbad == 0 && ! interrupted ))
}
