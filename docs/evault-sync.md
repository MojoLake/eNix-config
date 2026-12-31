# eVault on the NixOS laptop

The Home Manager user service `evault-sync.service` starts at login and runs
[Obsidian Headless Sync](https://obsidian.md/help/sync/headless) continuously
in `~/eVault`. Desktop Obsidian can be closed. Leave the desktop Sync core
plugin off on this laptop. The service checks that setting at startup.
The phone keeps using its own Sync plugin. The ecore worker syncs before
access and after edits, so a raw SSH file read can be stale.

## Check the connection

```sh
systemctl --user status evault-sync.service
journalctl --user -u evault-sync.service -n 20
ob sync-status --path "$HOME/eVault"
```

The status command shows the linked vault and configuration. Verify delivery
with a recent edit on another device or a fresh eOS MCP read. The service
discards routine output because it includes note names. Do not start a second
`ob sync` while it is running.

## Set up a replacement laptop

1. Back up the local vault. Confirm that desktop Sync has finished if it was
   in use, disable its Sync core plugin on this laptop and close Obsidian.
2. Apply the laptop Home Manager configuration. Stop the service before
   linking the vault. Sign in through the interactive prompts.

```sh
systemctl --user stop evault-sync.service
cd ~/eVault
umask 077
ob login
ob sync-list-remote
ob sync-setup --vault eVault --device-name nixos-laptop
ob sync-config --mode pull-only --conflict-strategy conflict --configs "" --file-types image,audio,video,pdf
ob sync
```

3. Check the notes against the backup and the remote vault, including
   `Stuff to do/Tekemislista.md`. Resolve differences before enabling uploads.

```sh
ob sync-config --mode bidirectional
systemctl --user start evault-sync.service
```

Conflicting edits create a copy for review. Obsidian settings stay local.
Keep credentials under `~/.config/obsidian-headless` out of Git and Nix.
To return to desktop Sync, stop the service and remove its Home Manager
configuration before enabling the desktop plugin.
