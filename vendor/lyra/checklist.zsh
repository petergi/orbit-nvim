# Lyra checklist. Load after ui.zsh. The calling script
#
#   - sets mode (menu, all or check), dry (true or false), here, title and install_label
#   - adds rows with add and add_task
#   - defines install_chosen, which installs the rows that wants says are chosen
#   - calls run_setup

# One entry per row. sel: 1 when chosen. state:
#   ok, missing
#   optional  not installed, which is fine. Never chosen by default
#   blocked   something else is in its place
typeset -a kind=() name=() text=() state=() sel=()
integer count=0

add() { # add <kind> <name> <description> <state> <chosen by default>
  local REPLY selected=${5:-}
  [[ $# == 5 && -n $1 && -n $2 && $selected == [01] ]] || return 2
  if [[ $1 == head ]]; then
    selected=0
  else
    case $4 in
      ok|blocked) selected=0 ;;
      optional|missing) ;;
      *) return 2 ;;
    esac
  fi
  # Names can also be identifiers. Reject ambiguous names instead of renaming them.
  lyra_text "$2"
  [[ $REPLY == "$2" ]] || return 2
  lyra_text "$3"
  kind+=("$1") name+=("$2") text+=("$REPLY") state+=("$4") sel+=("$selected")
  (( ++count ))
}

add_task() {
  (( $# == 3 )) || return 2
  integer selected=0
  [[ $3 == missing ]] && selected=1
  add task "$1" "$2" "$3" "$selected"
}

is() { if "$@" >/dev/null 2>&1; then print ok; else print missing; fi; }

can_choose() {
  [[ ${1:-} == <1-2147483647> ]] && (( $1 <= count )) &&
    [[ $kind[$1] != head && $state[$1] == (missing|optional) ]]
}

chosen() {
  integer i n=0
  for ((i=1; i<=count; ++i)); do
    [[ $sel[i] == 1 ]] && can_choose $i && (( ++n ))
  done
  print -r -- "$n"
}

in_state() {
  integer i n=0
  for ((i=1; i<=count; ++i)); do
    [[ $kind[i] != head && $state[i] == "$1" ]] && (( ++n ))
  done
  print -r -- "$n"
}

wants() {
  integer i
  for ((i=1; i<=count; ++i)); do
    [[ $kind[i] == task && $name[i] == "$1" && $sel[i] == 1 ]] && can_choose $i && return 0
  done
  return 1
}

draw_main_menu() {
  local i line=""
  measure 64
  frame=()
  if [[ $screen_mode == inline ]]; then
    [[ $dry == true ]] && line="${yellow}dry run$off"
    (( width < 36 )) && line=''
    box_top "$title" "$line"
  else
    frame+=("")
    [[ $dry == true ]] && line="${yellow}dry run: nothing will change$off"
    box_top "$title" "$line"
    box_row
    bar $ok $total $((width - 4))
    box_row "  $REPLY"
    line="  $green✓$off $ok installed"
    if ((missing > 0)); then line+="   $yellow●$off $missing missing"; else line+="   ${dim}nothing missing$off"; fi
    box_row "$line"
    box_row
    box_line
    box_row
  fi
  for i in {1..4}; do
    line=${labels[i]}
    if ((i == at)); then
      fit " ❯ $line" $((width - 2))
      box_row " $cyan$reverse$bold$REPLY$off"
    else
      fit "    $line" "$width"
      box_row "$REPLY"
    fi
  done
  [[ $screen_mode == inline ]] || box_row
  box_bottom
  [[ $screen_mode == inline ]] || frame+=("")
  frame+=("    ${dim}↑↓ move   enter choose   q quit$off")
  draw_frame
}

main_menu() { # sets choice to all, custom, doctor or quit
  integer at=1 ok missing total
  ok=$(in_state ok)
  missing=$(in_state missing)
  local -a ids=(all custom doctor quit)
  local -a labels=("$install_label ($(chosen))" "Choose what to install" "Check that everything works" "Quit")
  total=$((ok + missing + $(in_state blocked)))
  choice=quit
  bind up _lyra_prev k _lyra_prev down _lyra_next j _lyra_next \
    enter _lyra_pick_menu space _lyra_pick_menu q leave esc leave || return 2
  run_screen draw_main_menu
}

# Zsh functions see the local variables of the menu that called them.
_lyra_prev() { at=$(((at + 2) % 4 + 1)); }
_lyra_next() { at=$((at % 4 + 1)); }
_lyra_pick_menu() { choice=$ids[at]; leave; }

toggle() { # a heading toggles its whole group
  [[ ${1:-} == <1-2147483647> ]] && (( $1 <= count )) || return 2
  integer i=$1 j on=0
  if [[ $kind[i] != head ]]; then
    if can_choose $i; then
      [[ $sel[i] == 1 ]] && sel[i]=0 || sel[i]=1
    fi
    return 0
  fi
  for ((j=i+1; j<=count; ++j)); do
    [[ $kind[j] == head ]] && break
    can_choose $j && [[ $sel[j] == 0 ]] && on=1
  done
  for ((j=i+1; j<=count; ++j)); do
    [[ $kind[j] == head ]] && break
    can_choose $j && sel[j]=$on
  done
  return 0
}

set_all() {
  [[ ${1:-} == [01] ]] || return 2
  integer i
  for ((i=1; i<=count; ++i)); do
    can_choose $i && sel[i]=$1
  done
  return 0
}

draw_list() {
  local i line mark colour edge label about size thumb=0
  integer label_width
  measure 100
  label_width=$((width >= 54 ? 32 : width / 2))
  room=$((rows - 6))
  [[ $screen_mode == inline ]] && (( room > 7 )) && room=7
  ((room < 3)) && room=3
  ((room > count)) && room=$count
  ((top > count - room + 1)) && top=$((count - room + 1))
  ((at < top)) && top=$at
  ((at >= top + room)) && top=$((at - room + 1))
  # The thick part of the right-hand edge shows where you are in the list.
  size=$((room * room / count))
  ((size < 1)) && size=1
  ((count > room)) && thumb=$(((top - 1) * (room - size) / (count - room)))

  frame=("")
  if (( width < 40 )); then
    box_top "Choose" "$green$(chosen) chosen$off"
  else
    box_top "Choose what to install" "$green$(chosen) chosen$off"
  fi
  for ((i = top; i < top + room; i++)); do
    colour="" about="" edge=""
    if [[ "${kind[i]}" == head ]]; then
      label=" ${name[i]}" about=${tally[$i]:-} colour=$bold$cyan
    else
      case "${state[i]}" in
        ok) mark="✓" colour=$dim ;;
        blocked) mark="!" colour=$yellow ;;
        *) if [[ "${sel[i]}" == 1 ]]; then mark="●" colour=$green; else mark="○"; fi ;;
      esac
      label="   $mark ${name[i]##*/}" about=${text[i]}
      [[ "${state[i]}" == blocked ]] && about+=" (something else is there)"
    fi
    if (( i == at )) && [[ -z $reverse ]]; then
      label="❯ ${label# }"
    fi
    fit "$label" "$label_width"
    label=$REPLY
    fit "$about" $((width - label_width - 1))
    about=$REPLY
    if ((i == at)); then
      line="$cyan$reverse$label$about $off"
    else
      line="$colour$label$off$dim$about$off"
    fi
    ((count > room && i - top >= thumb && i - top < thumb + size)) && edge="$cyan┃$off"
    box_row "$line" "$edge"
  done
  box_bottom
  frame+=("    ${dim}✓ installed   ● will install   ○ skip$off")
  if ((cols >= 68)); then
    frame+=("    ${dim}↑↓ move   space tick   a all   n none   enter continue   q back$off")
  else
    frame+=("   ${dim}↑↓ move  Space toggle  Enter next  q back$off")
  fi
  draw_frame
}

move() {
  [[ ${1:-} == (|-)<0-65535> ]] || return 2
  at=$((at + $1))
  ((at < 1)) && at=1
  ((at > count)) && at=$count
  return 0
}

_lyra_list_key() {
  case $event in
    up|k) move -1 ;;
    down|j) move 1 ;;
    pgup) move -$room ;;
    pgdn) move $room ;;
    home) at=1 ;;
    end) at=$count ;;
    space) toggle "$at" ;;
    a) set_all 1 ;;
    n) set_all 0 ;;
    enter) go=true; leave ;;
  esac
}

pick() {
  (( count )) || return 1
  integer at=1 top=1 room=1 i group=0 n=0 all=0
  local go=false key
  local -a original=("${sel[@]}")
  local -A tally
  for ((i=1; i<=count; ++i)); do
    if [[ $kind[i] == head ]]; then
      group=$i n=0 all=0
    else
      (( ++all ))
      [[ $state[i] == ok ]] && (( ++n ))
      tally[$group]="$n of $all"
    fi
  done
  for key in up k down j pgup pgdn home end space a n enter; do
    bind "$key" _lyra_list_key || return 2
  done
  bind q leave esc leave || return 2
  if run_screen draw_list && [[ $go == true ]]; then return 0; fi
  sel=("${original[@]}")
  return 1
}

show_plan() {
  local -a packages
  local package line='' REPLY
  integer i
  print -r -- "${bold}To install${off}" || return 1
  for ((i=1; i<=count; ++i)); do
    [[ $sel[i] == 1 ]] && can_choose $i || continue
    if [[ $kind[i] == task ]]; then
      printf '  %-18s %s\n' "$name[i]" "$text[i]" || return 1
    else
      packages+=("${name[i]:t}")
    fi
  done
  (( ${#packages} )) || return 0
  printf '\n  Packages (%s):\n' "${#packages}" || return 1
  for package in "${packages[@]}"; do
    visible "$line $package"
    if (( REPLY > 74 )) && [[ -n $line ]]; then
      print -r -- "    $line" || return 1
      line=''
    fi
    line+="${line:+ }$package"
  done
  print -r -- "    $line"
}

show_state() {
  local i
  local -A mark
  mark=(ok "  $green✓$off" missing "  $yellow●$off" blocked "  $red✗$off" optional "  $dim○$off")
  for ((i = 1; i <= count; i++)); do
    if [[ "${kind[i]}" == head ]]; then
      printf '\n%s\n' "$bold$cyan${name[i]}$off"
    elif [[ -t 1 ]]; then
      printf '%s %-28s %s\n' "${mark[${state[i]}]}" "${name[i]##*/}" "$dim${text[i]}$off"
    else # doctor.sh reads these words
      printf '  %-8s %-28s %s\n' "${state[i]}" "${name[i]##*/}" "${text[i]}"
    fi
  done
  printf '\n%s installed, %s missing' "$(in_state ok)" "$(in_state missing)"
  (( $(in_state blocked) > 0 )) && printf ', %s blocked by something else' "$(in_state blocked)"
  print
}

# ------------------------------------------------------------------------------
# Installing
# ------------------------------------------------------------------------------

typeset -a failed=()
step() { local REPLY; lyra_text "$*"; print -rl -- "" "$cyan$bold❯ $REPLY$off"; }
fail() {
  local REPLY
  lyra_text "$1"
  failed+=("$REPLY")
  print -ru2 -- "${yellow}Failed: $REPLY$off"
  return 1
}

run_task() {
  (( $# == 3 )) || return 2
  wants "$1" || return 0
  step "$2"
  _lyra_function "$3" && "$3" || fail "$2"
}

_lyra_setup_menu() {
  setopt localoptions localtraps
  [[ -t 0 && -t 1 ]] || { print -ru2 -- "The menu needs a terminal. Use --all or --check instead."; return 2; }
  trap 'close_screen; exit 130' INT TERM HUP
  trap 'close_screen; exit 141' PIPE
  {
    open_screen "$display" || return 2
    while true; do
      main_menu || return 2
      case $choice in
        quit|all|doctor) return 0 ;;
        custom) pick && return 0 ;;
        *) return 2 ;;
      esac
    done
  } always {
    close_screen || return 2
  }
}

run_setup() {
  emulate -L zsh
  local display=${1-full}
  [[ $# -le 1 && $display == (full|inline) ]] || return 2
  local answer REPLY choice mode=${mode-} dry=${dry-true} title=${title-Lyra} install_label=${install_label-Install}
  integer i
  [[ $dry == (true|false) ]] || return 2
  case $mode in
    check)
      show_state
      [[ $(in_state missing) == 0 && $(in_state blocked) == 0 ]]
      return ;;
    menu)
      lyra_text "$title"; title=$REPLY
      lyra_text "$install_label"; install_label=$REPLY
      _lyra_setup_menu || return 2
      case $choice in
        quit) return 0 ;;
        doctor)
          [[ ${here:-} == /* && -f $here/doctor.sh && -x $here/doctor.sh ]] || return 2
          "$here/doctor.sh"
          return ;;
      esac ;;
    all) ;;
    *) print -ru2 -- 'Expected mode menu, all or check.'; return 2 ;;
  esac
  for ((i=1; i<=count; ++i)); do
    [[ $state[i] == blocked ]] &&
      print -r -- "${yellow}Skipping $name[i]: something else is already there.$off"
  done
  if [[ $(chosen) == 0 ]]; then
    print 'Nothing to install.'
    return 0
  fi
  show_plan || return 1
  [[ $dry == true ]] && return 0
  _lyra_function install_chosen || { print -ru2 -- 'Define install_chosen first.'; return 2; }
  if [[ $mode == menu ]]; then
    print -rn -- $'\nInstall these? [y/N] '
    if ! IFS= read -r answer || [[ ${(L)answer} != (y|yes) ]]; then
      print 'Nothing changed.'
      return 0
    fi
  fi
  failed=()
  install_chosen || return $?
  (( ! ${#failed} ))
}
