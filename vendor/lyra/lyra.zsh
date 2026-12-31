# Source Lyra from a standalone Zsh script. Resolve paths from this file.
source "${${(%):-%x}:A:h}/ui.zsh" || return 1
source "${${(%):-%x}:A:h}/checklist.zsh" || return 1
source "${${(%):-%x}:A:h}/report.zsh" || return 1
