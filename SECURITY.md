# Security and privacy

[Report a vulnerability privately](https://github.com/petergi/orbit-nvim/security/advisories/new).
Include your Orbit version, platform, expected behaviour and a minimal
example using a disposable profile. Leave out credentials, personal paths,
configuration files and the contents of your registry.

## Safety limits

Discovery reads filenames and metadata. Launching a profile runs code
with your normal account permissions. Inspect downloaded starters and
custom launchers first. Use a restricted environment for untrusted code.

Keep your configuration and state directories private. Orbit trusts the
owner of these directories. Snapshots and hidden archives can contain
personal settings. They remain on the same machine.

Before removing or restoring a profile, close all its editors and check
for custom links from other projects. Orbit checks common profile links,
directory identity, editor locks and standard swap files during removal.
It cannot see every external reference or independently launched editor.
If a filesystem lacks the required identity or safe rename support,
removal stops. Recovery refuses to overwrite a new configuration.
