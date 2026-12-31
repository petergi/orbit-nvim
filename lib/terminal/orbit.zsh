# The manager passes fixed fields as separate arguments, then the original
# editor arguments. No shell commands or filenames are evaluated as input.
set -u
ROOT=${0:A:h:h:h}
source "$ROOT/vendor/lyra/lyra.zsh" || exit 1
trap close_screen EXIT
trap 'exit 130' INT TERM HUP
trap 'exit 141' PIPE
accent=$cyan
if [[ ${ORBIT_THEME:-terminal} == mono ]]; then
  accent='' dim='' reverse='' bold='' off='' cyan='' green='' red='' yellow=''
elif [[ -n $cyan && ${TERM:-dumb} == *256color* ]]; then
  case ${ORBIT_THEME:-terminal} in
    dark) accent=$'\e[38;5;81m' ;;
    light) accent=$'\e[38;5;25m' ;;
  esac
fi
typeset -a names labels kinds plugins tools opened defaults catalog_names repos shown
integer profiles=$1
shift
for ((i=1; i<=profiles; ++i)); do
  names+=("$1")
  mark="  "
  [[ $6 == True ]] && mark="★ "
  labels+=("$mark$1")
  kinds+=("$2")
  plugins+=("$3")
  tools+=("$4")
  opened+=("${5/T/ }")
  defaults+=("$6")
  shift 6
done
integer catalogue=$1
shift
for ((i=1; i<=catalogue; ++i)); do
  catalog_names+=("$1")
  repos+=("$2")
  shift 2
done
labels+=("  Clean session" "+ Install a distribution")

mode=profiles query='' searching=false action=''
integer cursor=1 top=1 room=1 selected=0
refresh() {
  local -a choices
  local i
  if [[ $mode == profiles ]]; then
    choices=("${labels[@]}")
  else
    choices=("${catalog_names[@]}")
  fi
  shown=()
  for ((i=1; i<=${#choices}; ++i)); do
    [[ ${(L)choices[i]} == *"${(L)query}"* ]] && shown+=("$i")
  done
  cursor=1 top=1
}

# Compose the details from the same inventory as the list. Moving the
# cursor or resizing the window never launches a profile or re-scans disk.
typeset -a preview
preview_selection() {
  integer pane=$1
  if ((selected == 0)); then
    preview=("Change your search" "Esc clears the filter")
  elif [[ $mode == catalogue ]]; then
    preview=("github.com/$repos[selected]" "Review the code before launching.")
    if ((pane)); then
      preview=("$catalog_names[selected]" "$preview[1]" "" "Enter to review the install plan." "$preview[2]")
    fi
  elif ((selected <= profiles)); then
    local profile=$names[selected] kind=$kinds[selected]
    if ((pane)); then
      [[ $defaults[selected] == True ]] && kind+="  ·  Default"
      # The list truncates long names. Keep the full name in the preview.
      preview=("${profile[1,pane]}")
      if (( ${#profile} > pane )); then
        preview+=("${profile[pane+1,-1]}")
      fi
      preview+=("${(C)kind}" "" "Plugins       $plugins[selected]"
        "Mason tools   $tools[selected]" "Last opened   $opened[selected]")
    else
      local plugin_label=plugins tool_label=tools
      [[ $plugins[selected] == 1 ]] && plugin_label=plugin
      [[ $tools[selected] == 1 ]] && tool_label=tool
      preview=("$kind  ·  $plugins[selected] $plugin_label  ·  $tools[selected] $tool_label" "Last opened   $opened[selected]")
    fi
  elif ((selected == profiles+1)); then
    preview=("Neovim --clean" "Skip your usual startup configuration.")
  else
    preview=("Install a separate profile" "Existing configurations stay in place.")
  fi
}

# The manager checks eligibility again before offering a removal plan.
can_remove() {
  [[ $mode == profiles ]] && ((selected && selected <= profiles)) &&
    [[ $kinds[selected] == (clone|catalogue) ]]
}

draw() {
  local i index row heading count_text
  integer available divider=0 height active
  measure 120
  if ((cols >= 100 && rows >= 14)); then
    divider=$((width * 2 / 5))
    available=$((rows-7))
  else
    ((width > 88)) && width=88
    available=$((rows-11))
  fi
  ((available < 2)) && available=2
  room=$((available < ${#shown} ? available : ${#shown}))
  ((room < 1)) && room=1
  ((cursor > ${#shown})) && cursor=${#shown}
  ((cursor < 1)) && cursor=1
  ((cursor >= top+room)) && top=$((cursor-room+1))
  ((cursor < top)) && top=cursor
  ((top+room-1 > ${#shown})) && top=$((${#shown}-room+1))
  ((top < 1)) && top=1
  selected=${shown[cursor]:-0}
  frame=()
  heading="Orbit  ·  Profiles"
  [[ $mode == catalogue ]] && heading="Orbit  ·  Catalogue"
  count_text="${#shown} choices"
  ((${#shown} == 1)) && count_text="1 choice"
  ((width < 38)) && count_text=''
  box_top "$heading" "$count_text"
  if $searching; then
    fit " / $query▏" "$width"
    box_row "$accent$REPLY$off"
  elif [[ $mode == profiles ]]; then
    fit ' ★ default   / search   i catalogue' "$width"
    box_row "$dim$REPLY$off"
  else
    fit ' Select a starter to review the install plan.' "$width"
    box_row "$dim$REPLY$off"
  fi
  box_line
  if ((divider)); then
    preview_selection $((width-divider-3))
    height=$((room > 7 ? room : 7))
  else
    preview_selection 0
    height=$room
  fi
  for ((i=1; i<=height; ++i)); do
    row='' active=0
    if ((selected == 0 && i == 1)); then
      row=" No matches"
    elif ((selected && i <= room)); then
      index=$shown[top+i-1]
      if [[ $mode == profiles ]]; then
        row=$labels[index]
      else
        row="  $catalog_names[index]"
      fi
      if ((top+i-1 == cursor)); then
        row=" ❯ $row" active=1
      else
        row="   $row"
      fi
    fi
    if ((divider)); then
      columns_row "$row" "  ${preview[i]:-}" "$divider" "$active" || return 1
    else
      fit "$row" "$width"
      if ((active)); then
        box_row "$accent$reverse$bold$REPLY$off"
      else
        box_row "$REPLY"
      fi
    fi
  done
  if ((!divider)); then
    box_line
    fit " $preview[1]" "$width"
    box_row "$bold$REPLY$off"
    fit " $preview[2]" "$width"
    box_row "$dim$REPLY$off"
  fi
  box_bottom
  if $searching; then
    frame+=("   Type to filter   Enter choose   Esc clear")
  elif [[ $mode == profiles ]]; then
    if ((cols < 57)); then
      frame+=("  Enter launch  Space default  q quit"
        "  p folder  c clone  b save  r restore")
    else
      frame+=("   j k move   Enter launch   Space default   q quit"
        "   p use for folder   c clone   b backup   r restore")
    fi
    if can_remove; then
      frame+=("   D remove   R recover")
    else
      frame+=("   R recover a removed profile")
    fi
  else
    frame+=("   j k move   Enter review   / search   q back")
  fi
  draw_frame
}

open_screen || exit 1
refresh
while [[ -z $action ]]; do
  draw || exit 1
  next_event
  [[ $event == closed ]] && exit 1
  if $searching; then
    case $event in
      esc) query='' searching=false; refresh; continue ;;
      $'\x7f'|$'\b') query=${query%?}; refresh; continue ;;
      [a-zA-Z0-9._-]) ((${#query} < 64)) && query+=$event; refresh; continue ;;
    esac
  fi
  case $event in
    up|k) (( --cursor )) ;;
    down|j) (( ++cursor )) ;;
    home) cursor=1 ;;
    end) cursor=${#shown} ;;
    pgup) (( cursor-=room )) ;;
    pgdn) (( cursor+=room )) ;;
    /) searching=true ;;
    q|esc)
      [[ $mode == profiles ]] && exit 0
      mode=profiles; refresh ;;
    i) mode=catalogue; refresh ;;
    enter)
      ((selected)) || continue
      if [[ $mode == catalogue ]]; then
        action=install
      elif ((selected <= profiles)); then
        action=launch
      elif ((selected == profiles+1)); then
        action=clean
      else
        mode=catalogue query='' searching=false; refresh
      fi ;;
    D) can_remove && action=remove ;;
    R) [[ $mode == profiles ]] && action=recover ;;
    space|p|c|b|r)
      $searching && continue
      [[ $mode == profiles ]] && ((selected && selected <= profiles)) || continue
      case $event in
        space) action=default ;;
        p) action=project ;;
        c) action=clone ;;
        b) action=backup ;;
        r) action=restore ;;
      esac ;;
  esac
done
close_screen || exit 1
case $action in
  clean) exec "$ROOT/bin/orbit" clean "$@" ;;
  recover) exec "$ROOT/bin/orbit" recover ;;
  clone)
    print -n 'New profile name (Enter to cancel): '
    IFS= read -r target || exit 0
    [[ -n $target ]] || exit 0
    exec "$ROOT/bin/orbit" clone "$names[selected]" "$target" ;;
  install) exec "$ROOT/bin/orbit" install "$catalog_names[selected]" ;;
  launch) exec "$ROOT/bin/orbit" launch "$names[selected]" "$@" ;;
  *) exec "$ROOT/bin/orbit" "$action" "$names[selected]" ;;
esac
