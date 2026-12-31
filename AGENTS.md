# Orbit contributor guidance

Orbit is a standalone Neovim profile manager. Keep it usable without an
Apogee checkout. Use the Python standard library, POSIX launchers and native
Zsh for the picker. Do not edit the bundled Lyra runtime in place.

Use disposable homes and XDG roots for every test. Never source an unknown
profile, overwrite occupied destinations or change real shell settings.
Keep credentials, local paths and profile contents out of commits and logs.
Keep command help, the picker and README in sync. Preserve the upstream
licences and attribution.

Run the checks before submitting a change.

```sh
python3 -B -m unittest discover -s tests -v
shellcheck bin/*
for file in lib/terminal/*.zsh shell/*.zsh vendor/lyra/*.zsh; do
  zsh -n "$file"
done
(cd vendor/lyra && shasum -a 256 -c SHA256SUMS)
```
