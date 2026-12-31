# Lyra

This directory bundles the runtime modules of
[Lyra](https://github.com/petergi/lyra-zsh) version 0.2.0.
See [VERSION](VERSION) and [LICENSE](LICENSE).

Orbit sources the bundled copy from its own checkout. No dotfiles
or separate Lyra installation are needed. Update the four Zsh modules,
the version file and the licence together. Refresh [SHA256SUMS](SHA256SUMS)
from the reviewed Lyra release and check the bundle before committing.

## Origins

Lyra grew out of the installer and health checks in the author’s dotfiles.
[tuish](https://github.com/alganet/tuish) inspired its named keyboard
events, buffered drawing and approach to keeping menus responsive while
a key is held. Lyra uses Zsh to build grouped checklists and run health
checks in parallel.
