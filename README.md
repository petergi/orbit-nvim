# Orbit

Pick a Neovim setup for each project. Keep your daily editor intact while
you try a distribution, experiment with plugins or work in a different stack.

Orbit discovers existing configurations, remembers folder preferences and
opens Neovim with the right `NVIM_APPNAME`. It works independently of
[ApogeeNvim](https://github.com/petergi/ApogeeNvim), where it started.

![Orbit showing starter templates and the selected repository](docs/orbit-wide.png)

[Orbit v0.1.0](https://github.com/petergi/orbit-nvim/releases/tag/v0.1.0)
is the first stable release. If you already use the preview, you have
the same files and can keep your existing profiles.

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
| **D** | Review removal of a clone or starter |
| **R** | Choose a removed configuration to recover |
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

## Remove a trial profile and bring it back

Close every editor using the profile first. Select the copy in the picker
and press **Shift-d**. Review the paths and affected project choices.
Press Enter to cancel or type **y** to confirm. **Shift-r** opens the
recovery list. Lowercase **r** restores a snapshot instead.

For the example above, run these in a terminal.

```sh
orbit remove lab --dry-run
orbit remove lab
orbit removed
orbit recover
```

Orbit moves the configuration to a hidden sibling named
`.orbit-removed-<ID>`. It keeps the name reserved and leaves plugins,
state, caches and backups in place. A removed global default falls back
to `nvim`. Recovery restores previous choices unless you made a new
selection. If interrupted, use the same recovery list to finish.

Only clones and starters that this installation can verify are eligible.
Original, discovered, linked and older unverified profiles stay in place.
Orbit checks editor locks and standard swap files. A separately launched
editor can leave neither. See [safety limits](SECURITY.md).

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

## Licence and origins

Orbit is derived from
[ApogeeNvim’s profile manager](https://github.com/petergi/ApogeeNvim)
and distributed under [GPLv3](LICENSE). The picker includes
[Lyra](vendor/lyra/README.md), a
native Zsh terminal toolkit. Starter configurations belong to their
respective projects and are fetched only on request.
