# Lyra terminal drawing, key events and screen management.
# Plain zsh, and nothing else is needed.
#
# A screen is a function that draws, plus keys that are bound to actions:
#
#   previous() { (( at > 1 )) && (( --at )); return 0; }
#   bind up previous q leave
#   run_screen draw_menu
#
# The ideas (events with names, key bindings, one write per frame, and redraws that
# wait while a key is held) come from https://github.com/alganet/tuish.

zmodload zsh/langinfo zsh/zselect || return 1
# The lines and symbols need UTF-8, which every Mac terminal can show.
if [[ ${langinfo[CODESET]} != UTF-8 ]]; then
  unset LC_ALL
  LC_CTYPE=en_US.UTF-8
fi

bold=$'\e[1m' dim=$'\e[2m' reverse=$'\e[7m' off=$'\e[0m'
red=$'\e[31m' green=$'\e[32m' yellow=$'\e[33m' cyan=$'\e[36m'
[[ -t 1 && -z ${NO_COLOR:-} && ${TERM:-} != dumb ]] || bold='' dim='' reverse='' off='' red='' green='' yellow='' cyan=''

rows=24 cols=80 # the terminal
width=76        # inside a box
frame=()        # the lines of the screen being drawn

# Keep data on one line. Apply styles after cleaning, never to the raw field.
lyra_text() {
  local controls=$'\u0080-\u009f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069'
  REPLY=${1//[[:cntrl:]${~controls}]/ }
}

measure() { # sets rows, cols and width. Give it the widest a box may be
  [[ ${1:-} == <1-10000> ]] || return 2
  local size
  size=$(stty size 2>/dev/null || stty size 2>/dev/null </dev/tty) && [[ $size == <1-65535>' '<1-65535> ]] &&
    rows=${size% *} cols=${size#* }
  width=$((cols - 6))
  ((width > $1)) && width=$1
  ((width < 20)) && width=20
  return 0
}

fit() { # fit <text> <columns>: cuts or pads the text. Sets REPLY
  [[ ${2:-} == <0-10000> ]] || return 2
  lyra_text "$1"
  REPLY=${(mr:$2:)REPLY}
  # Zsh can retain a double-width glyph with just one column left.
  if (( ${(m)#REPLY} > $2 )); then
    while (( ${(m)#REPLY} > $2 )); do REPLY=${REPLY%?}; done
    REPLY=${(mr:$2:)REPLY}
  fi
}

visible() { # the columns that text takes up, without its colours. Sets REPLY
  setopt localoptions extendedglob
  local plain=${1//$'\e['[0-9;]#m/}
  REPLY=${(m)#plain}
}

# The parts of a box. Each adds one line to the frame.
box_top() { # box_top <title> <text on the right>
  local left="─ $bold$1$off$dim " right=""
  [[ -n ${2:-} ]] && right=" $off$2$dim ─"
  visible "$left$right"
  local n=$((width - REPLY))
  ((n < 0)) && n=0
  frame+=("  $dim╭$left${(l:$n::─:):-}$right╮$off")
}
box_line() { frame+=("  $dim├${(l:$width::─:):-}┤$off"); }
box_bottom() { frame+=("  $dim╰${(l:$width::─:):-}╯$off"); }
box_row() { # box_row [text] [right-hand edge]
  visible "${1:-}"
  local n=$((width - REPLY))
  ((n < 0)) && n=0
  frame+=("  $dim│$off${1:-}${(l:$n:):-}${2:-$dim│$off}")
}

# Compose two plain text cells, keeping styling outside the width calculation.
columns_row() {
  [[ $# == (3|4) && $3 == <1-9998> && ${4-0} == [01] ]] || return 2
  (( $3 + 1 < width )) || return 2
  local left REPLY
  fit "$1" "$3" || return 2
  left=$REPLY
  if [[ ${4-0} == 1 ]]; then
    left="${accent-$cyan}$reverse$bold$left$off"
  fi
  fit "$2" "$(( width - $3 - 1 ))" || return 2
  box_row "$left$dim│$off$REPLY"
}

bar() { # bar <part> <whole> <columns>: a progress bar. Sets REPLY
  [[ ${1:-} == <0-2147483647> && ${2:-} == <0-2147483647> && ${3:-} == <0-10000> ]] || return 2
  integer full=0
  (( $2 > 0 )) && (( full = ($1 > $2 ? $2 : $1) * $3 / $2 ))
  REPLY="$green${(l:$full::━:):-}$off$dim${(l:$(($3 - full))::━:):-}$off"
}

print_frame() {
  print -rl -- "${frame[@]}" || return 1
  frame=()
}

# Keep the default alternate screen. Inline mode owns only its printed rows.
on_screen=false saved_tty='' screen_mode=full
integer _inline_rows=0
open_screen() {
  [[ $# -le 1 && ${1-full} == (full|inline) ]] || return 2
  [[ -t 0 && -t 1 && $on_screen == false ]] || return 1
  saved_tty=$(command stty -g) && [[ -n $saved_tty ]] || return 1
  screen_mode=${1-full}
  _inline_rows=0
  on_screen=true
  if ! command stty -echo -icanon min 1 time 0; then
    close_screen
    return 1
  fi
  if [[ $screen_mode == inline ]]; then
    print -rn -- $'\e[?25l\e[?7l'
  else
    print -rn -- $'\e[?1049h\e[?25l\e[?7l'
  fi
}

# Park the cursor on the final row. Never use absolute cursor positioning or
# erase-to-end-of-screen on the main buffer. An empty frame removes the menu.
_lyra_inline_frame() {
  local out=$'\r'
  integer shown=$(( $# < rows ? $# : rows ))
  integer old=$(( _inline_rows < rows ? _inline_rows : rows ))
  integer height=$(( old > shown ? old : shown )) i
  (( old > 1 )) && out+=$'\e['$((old - 1))A
  for ((i=1; i<=height; ++i)); do
    (( i > 1 )) && out+=$'\r\n'
    out+=$'\e[2K'
    (( i <= shown )) && out+=$argv[i]
  done
  integer back=$(( height - (shown > 0 ? shown : 1) ))
  (( back > 0 )) && out+=$'\e['${back}A
  print -rn -- "$out"$'\r' || return 1
  _inline_rows=$shown
}
close_screen() {
  [[ $on_screen == true ]] || return 0
  local rc=0
  command stty "$saved_tty" || rc=1
  if [[ $screen_mode == inline ]]; then
    _lyra_inline_frame || rc=1
    print -rn -- $'\e[?7h\e[?25h' || rc=1
  else
    print -rn -- $'\e[?7h\e[?25h\e[?1049l' || rc=1
  fi
  (( rc == 0 )) || return 1
  on_screen=false screen_mode=full
}
draw_frame() { # redraws in one go, without clearing first, so it never flickers
  local rc=0 eol=$'\e[K\n'
  if [[ $screen_mode == inline ]]; then
    _lyra_inline_frame "${frame[@]}" || rc=1
  else
    print -rn -- $'\e[?2026h\e[H'"${(pj:$eol:)frame[1,rows]}"$'\e[K\e[J\e[?2026l' || rc=1
  fi
  frame=()
  return $rc
}

# Events. next_event sets event to a key name such as up, enter or space, to the
# character typed, to resize, or to closed when the terminal has gone away. Set tick
# to a number of seconds to also get a tick event that often while no key is pressed.
event='' resized=false tick=0
TRAPWINCH() { resized=true; }

next_event() {
  local -a reply
  local a b='' since=$SECONDS polls=0 current
  while true; do
    if [[ $resized == true ]]; then
      resized=false event=resize
      return
    fi
    # A timed byte read can block until the next key on macOS. Poll the
    # terminal first so a window resize also wakes an idle screen.
    if zselect -t 15 -r 0; then
      read -rsk1 a && break
      event=closed
      return
    fi
    [[ -t 0 ]] || { event=closed; return; }
    # Some shells defer WINCH while blocked in zselect. Check the terminal
    # occasionally when idle, without starting subprocesses while scrolling.
    if (( ++polls >= 4 )); then
      polls=0
      if current=$(stty size 2>/dev/null || stty size 2>/dev/null </dev/tty) && [[ $current == <1-65535>' '<1-65535> && $current != "$rows $cols" ]]; then
        event=resize
        return
      fi
    fi
    if [[ $tick == <1-86400> ]] && (( SECONDS - since >= tick )); then
      event=tick
      return
    fi
  done
  case $a in
    $'\n' | $'\r') event=enter ;;
    ' ') event=space ;;
    $'\C-c') event=q ;;
    $'\e')
      event=esc
      zselect -t 5 -r 0 && read -rsk1 a || return 0
      [[ $a == ('['|O) ]] || { event=unknown; return 0; }
      while (( ${#b} < 16 )) && zselect -t 5 -r 0 && read -rsk1 a; do
        b+=$a
        [[ $a == [A-Za-z~] ]] && break
      done
      case $b in
        A) event=up ;;
        B) event=down ;;
        H | '1~') event=home ;;
        F | '4~') event=end ;;
        '5~') event=pgup ;;
        '6~') event=pgdn ;;
        *) event=unknown ;;
      esac
      ;;
    *) event=$a ;;
  esac
}

typeset -A bindings
leaving=false
# Bind names of already defined Zsh functions. Never parse a binding as code.
_lyra_function() {
  setopt localoptions extendedglob
  [[ ${1:-} == [a-zA-Z_][a-zA-Z0-9_]# && -n ${functions[$1]+defined} ]]
}

bind() {
  local -A pending
  (( $# && $# % 2 == 0 )) || return 2
  while (( $# )); do
    [[ -n $1 ]] && _lyra_function "$2" || return 2
    pending[$1]=$2
    shift 2
  done
  bindings+=("${(@kv)pending}")
}
leave() { leaving=true; }

run_screen() {
  (( $# == 1 )) || return 2
  local handler
  local -a reply
  integer waited=0
  leaving=false
  {
    _lyra_function "$1" || return 2
    "$1" || return 1
    while [[ $leaving == false ]]; do
      next_event
      [[ $event != closed ]] || return 1
      handler=${bindings[$event]:-}
      if [[ -n $handler ]]; then
        _lyra_function "$handler" || return 2
        "$handler" || return 1
      fi
      [[ $leaving == true ]] && break
      # Drain short key bursts before drawing another frame.
      if (( waited < 8 )) && zselect -t 0 -r 0; then
        (( ++waited ))
        continue
      fi
      waited=0
      "$1" || return 1
    done
    return 0
  } always {
    bindings=()
  }
}
