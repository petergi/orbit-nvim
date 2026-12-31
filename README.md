# Orbit

Pick a Neovim setup for each project. Keep your daily editor intact while
you try a distribution, experiment with plugins or work in a different stack.

Orbit discovers existing configurations, remembers folder preferences and
opens Neovim with the right `NVIM_APPNAME`. It works independently of
[ApogeeNvim](https://github.com/petergi/ApogeeNvim), where it started.

![Orbit showing starter templates and the selected repository](docs/orbit-wide.png)

## Try it from the checkout

Use macOS or Linux with Python 3.9+, Neovim with `NVIM_APPNAME` support
and Zsh for the interactive picker. Git is required to fetch starters.
The command line uses the Python standard library.

```sh
./bin/orbit list
./bin/orbit
```

To keep the command on your PATH, run these from the checkout.

```sh
./bin/install --dry-run
./bin/install
export PATH="$HOME/.local/bin:$PATH"
orbit --version
```

The installer links `~/.local/bin/orbit` to this checkout. Keep the folder
in place. It refuses to overwrite an existing command and leaves your
shell startup files and editor profiles alone. The export above lasts
for this shell.

## Use the picker

Run `orbit` in a terminal. When piped, it prints a list. Press **q** to
leave. Narrow windows move the details below the choices.

| Key | Action |
| --- | --- |
| **j / k** or arrows | Move up or down |
| **/** | Search by name |
| **Enter** | Open a profile or review a starter |
| **Space** | Set Orbit’s global default |
| **p** | Remember a profile for this folder and its children |
| **c** | Clone the selected configuration under a new name |
| **b / r** | Back up or restore the configuration |
| **i** | Browse AstroNvim, Kickstart, LazyVim and NvChad starters |

To see where a template would go, try `orbit install kickstart --dry-run`.
After confirmation, Orbit fetches the starter and records its Git revision.
Inspect its code before launching it. **Clean session** opens Neovim with
`--clean`.

## Try a change on one project

From a project folder, preview a copy of your standard Neovim configuration.
If the destination looks right, create the copy and associate it with
that folder.

```sh
orbit clone nvim lab --dry-run
orbit clone nvim lab --yes
orbit project lab
orbit launch @default README.md
```

Edit the copy in `~/.config/lab`. It has its own plugin, state and cache
directories. Cloning includes standard editor resources and the plugin
lockfile. It skips hidden files, links, `local.lua`, Git history and
nonstandard top-level files. Review custom paths before launching a copy.

The nearest parent folder with a preference wins. An explicit
`NVIM_APPNAME` takes priority for `@default`. To remove the association,
run `orbit forget` in the same folder. This keeps the profile.

## Backup and restore

Use **b** before making a risky change. Use **r** to choose a snapshot
and confirm the restore. Orbit keeps the replaced configuration in a hidden
sibling directory. Backups contain configuration files, excluding Git
history. A symlink is saved as a link, so back up its target separately.
Plugins, caches and external programs have their own lifecycles.

## Optional Zsh integration

From the checkout, use `source shell/orbit.zsh` to define `nvims`. Then
`nvims .` opens the picker with the current folder as an editor argument.
For persistent use, source the file by its full path in your Zsh setup.

To let plain `nvim` follow project preferences too, set
`ORBIT_ROUTE_NVIM=1` before sourcing. Choose only one routing helper if you
already use another profile switcher.

## Profiles and privacy

- Orbit looks for `init.lua` or `init.vim` in immediate children of
  `~/.config`. Discovery never executes a profile. Names start with an
  ASCII letter or digit and allow letters, digits, dots, underscores and
  hyphens up to 64 characters.
- Profiles run with your normal permissions. Open only trusted code.
  Private settings and backups may contain sensitive information.
- Preferences, recent launches and snapshots live under
  `~/.local/state/orbit-nvim`. Orbit respects the XDG config, state, cache
  and data directories. Project preferences stay outside your repositories.
- Standalone Orbit has a separate registry from the bundled Apogee manager.
  It can open the main Apogee profile. Use Apogee’s own tools to clone,
  back up or restore that managed installation.
- See `orbit --help` for scripting commands and `orbit list --json` for
  a machine-readable inventory.

## Planned work

- [ ] Add **Remove install** to the picker and command line. Show affected
  paths and defaults before confirming, offer a recoverable backup and
  protect active profiles and shared files.

## Licence and origins

Orbit is derived from ApogeeNvim’s profile manager and distributed under
[GPLv3](LICENSE). The picker includes [Lyra](vendor/lyra/README.md), a
native Zsh terminal toolkit. Starter configurations belong to their
respective projects and are fetched only on request.
