<div align="center">

<img src="maze_backup/gui/logo/maze-backup-256.png" alt="Maze Backup logo" width="128">

# MAZE BACKUP

**Encrypted backups, made simple**

*Developed for [Maze Linux](https://github.com/berk-kucuk/MazeLinux)*

*USB disks · rsync.net · Nextcloud · Google Drive · SFTP — encrypted before they leave your computer*

---

![Maze Backup — versions of a backup](screenshots/overview.png)

<table>
  <tr>
    <td align="center"><img src="screenshots/wizard.png" alt="New backup wizard" width="400"><br><sub><b>New backup</b>: five steps, one destination per backup</sub></td>
    <td align="center"><img src="screenshots/activity.png" alt="Activity" width="400"><br><sub><b>Activity</b>: every backup, clean-up and check</sub></td>
  </tr>
  <tr>
    <td align="center" colspan="2"><img src="screenshots/overview-light.png" alt="Light theme" width="400"><br><sub>Light theme</sub></td>
  </tr>
</table>

</div>

---

## What it does

Maze Backup copies the folders you choose to a destination you choose, on a
schedule, and keeps older versions so you can go back in time. Every file
is **encrypted on your computer** before it goes anywhere, so the disk,
server or cloud that stores it only ever sees ciphertext.

| Destination | How it connects |
|---|---|
| **USB stick or external disk** | Found by filesystem UUID, so it works whatever it is mounted as. It is mounted automatically and can be backed up the moment it is plugged in. A plain folder (another disk, a NAS mount) works too. |
| **rsync.net** | SFTP with a dedicated SSH key for each backup |
| **Any SFTP server** | Same as rsync.net, with a custom port |
| **Nextcloud** | WebDAV through rclone; the app password stays in the desktop keyring |
| **Google Drive** | rclone with the `drive.file` scope: Maze Backup can only see the files it created |

Each backup lives in **a folder of its own** at the destination, named when
you create it (`MazeBackup/<name>` by default). Two backups never share a
repository, and the wizard refuses a folder that already holds one.

## How it works

Maze Backup is a PyQt6 front end and scheduler for [restic](https://restic.net).
Encryption, deduplication, compression, snapshots and integrity checks all
come from restic. **Maze Backup does no cryptography of its own.**

| | |
|---|---|
| Encryption | AES-256-CTR with Poly1305-AES authentication (restic) |
| Key derivation | scrypt, from the backup password |
| Storage | content-defined chunks, deduplicated and compressed |
| Nextcloud / Google Drive | restic's rclone backend |
| Schedule | systemd user timers (`maze-backup-<id>.timer`) with `Persistent=true`, so a backup missed while the computer was off runs after the next boot |
| Passwords | desktop keyring through `secret-tool` (Secret Service), or asked for each session |

Each backup run:

1. backs up the chosen folders through the filters below
2. applies the retention policy (by default 7 daily, 4 weekly, 12 monthly and 2 yearly versions)
3. prunes data no version uses any more, once a week
4. every 30 days, re-reads and decrypts 1% of the stored data to prove it is intact (**Verify** checks 5% on demand)

> [!WARNING]
> **If the backup password is lost, the backup cannot be recovered.** Nobody
> can reset it: not Maze Backup, not the storage provider. The wizard asks
> you to confirm that the password is stored somewhere safe.

## What gets backed up

| Rule | Default |
|---|---|
| **Hidden items in your home folder** (`~/.cache`, `~/.mozilla`, `~/.bashrc`…) | Skipped, except `~/.ssh` and `~/.gnupg`. Other exceptions can be ticked. |
| **Hidden items in a folder you chose yourself** (a project's `.git`, `.env`, `.github`) | Always kept |
| **Caches and temporary files**: `~/.cache`, Trash, browser and app caches, Steam games, `node_modules`, `__pycache__`, `.venv`, `*.tmp`, `*.swp`, `*.part`, `*.crdownload` | Skipped (can be turned off) |
| **Your own patterns** | Any number of restic exclude patterns |
| **Large files** | No limit by default; an optional size limit skips anything bigger |

The plan's **Settings** tab has a **Preview** button. It runs restic in
dry-run mode and shows exactly what would be backed up and what would be
skipped.

File contents, permissions (the executable bit included), symbolic links
(kept as links, even broken ones), hard links and modification times are all
restored as they were.

## Scheduling

- **Manual, hourly, daily or weekly**, at a time you pick
- **When the disk is plugged in** (USB and external disks)
- **Only on mains power** (optional): checked by systemd at every run, so a laptop on battery skips the run
- Runs whether or not the window or the tray icon is open; the tray icon only adds "back up when plugged in" and notifications
- If systemd does not accept a timer, the backup's page says so instead of looking scheduled

## Getting files back

**On this computer.** Every backup has a **Versions** tab. Pick a version,
tick files or folders (or none for everything), and **Restore** them into a
new folder or back to where they were. **Open as folder** mounts the backup
read-only in the file manager (needs `fuse3`); files are fetched and
decrypted as they are opened.

**On a new or reinstalled computer.** Choose **Restore from another backup**,
pick where the backup is, connect, and enter the backup password. Nothing
else from the old computer is needed: no settings file and no key file. The
backup is connected *restore only*: it is read, never written to, and no
schedule is created. `tests/test_restore_elsewhere.py` does exactly this
between two empty home folders and compares every restored file byte for
byte.

**Without Maze Backup.** Backups are plain restic repositories. If Maze
Backup is ever unavailable, restic alone and the password are enough:

```bash
# USB disk / folder
restic -r /run/media/$USER/<disk>/MazeBackup/<name> snapshots
# rsync.net or SFTP
restic -r sftp:<user>@<host>:MazeBackup/<name> restore latest --target ~/Restored
# Nextcloud / Google Drive (any rclone remote pointing at the same place)
restic -r rclone:<remote>:MazeBackup/<name> mount ~/mnt
```

## Security

- **Encryption happens locally.** Only ciphertext reaches the destination.
- **Server identity is checked before your password is sent.** For rsync.net and SFTP, the wizard fetches the server's host key fingerprints. You compare them with the ones your provider publishes and confirm. The key is pinned for that backup (`StrictHostKeyChecking=yes`), so a server that later presents a different key is refused. Nothing is trusted on first sight.
- **One SSH key per backup.** Each backup gets its own passphrase-less ed25519 key, so scheduled runs need no password and each key can be revoked on the server on its own. The account password is used once to install the key; it reaches `ssh` through `SSH_ASKPASS` and an environment variable, never the command line, and it is not stored.
- **Secrets stay out of files and argv.** The Nextcloud app password and the backup passwords live in the keyring. They are passed to rclone and restic through the environment, never on the command line.
- **Private files.** Everything under `~/.config/maze-backup` and `~/.local/state/maze-backup` is created `0700`/`0600`, and written atomically.
- **The settings file is never lost.** A `config.json` that cannot be read is moved aside as `config.json.broken-<time>` and reported, and a single plan that cannot be understood is kept as it is.
- **Least privilege for Google Drive.** The `drive.file` scope only gives access to files Maze Backup created itself.

## Files

| Path | Contents |
|---|---|
| `~/.config/maze-backup/config.json` | backup plans and settings |
| `~/.config/maze-backup/rclone.conf` | rclone remotes: the Google token; Nextcloud **without** its password |
| `~/.config/maze-backup/ssh/id_ed25519_<id>` | per-backup SSH keys |
| `~/.config/maze-backup/ssh/known_hosts_<id>` | the server host keys you confirmed |
| `~/.local/state/maze-backup/history.jsonl` | activity history |
| `~/.cache/maze-backup/restic/` | restic's local cache (safe to delete) |
| `~/.config/systemd/user/maze-backup@.service`, `maze-backup-<id>.timer` | schedules |
| `~/.config/systemd/user/maze-backup@<id>.service.d/power.conf` | "only on mains power" |

## Installation

### Maze Linux

Maze Backup is in the Maze Linux repository:

```bash
sudo pacman -S maze-backup
```

### Other distributions

Add the Maze Linux repository first. The steps are on
**[mazelinux.com.tr](https://mazelinux.com.tr)**. Then install it with the
same command:

```bash
sudo pacman -S maze-backup
```

The repository is a pacman repository, so this works on Arch Linux and
Arch-based distributions.

### Building from source

To build and install the package yourself on Arch:

```bash
./build-pkg.sh
```

The script runs the test suite, builds `dist-pkg/maze-backup-<version>-1-any.pkg.tar.zst`
with `makepkg`, and prints the install command. It never asks for root; you
install it yourself:

```bash
sudo pacman -U dist-pkg/maze-backup-*.pkg.tar.zst
```

| Dependency | Needed for |
|---|---|
| `maze-python` | the shared Maze Python runtime with PyQt6 (`/opt/maze/venv`) |
| `restic` | everything: encryption, snapshots, restore |
| `openssh` | rsync.net and SFTP |
| `util-linux`, `systemd` | finding disks (`lsblk`), scheduled backups |
| `rclone` *(optional)* | Nextcloud and Google Drive |
| `libsecret` *(optional)* | remembering passwords in the keyring |
| `udisks2` *(optional)* | mounting a backup disk when it is plugged in |
| `libnotify` *(optional)* | desktop notifications |
| `fuse3` *(optional)* | **Open as folder** |

## Command line

```bash
maze-backup                 # open the window
maze-backup --background    # start hidden in the tray (used by autostart)
maze-backup --list          # list backup plans with their ids
maze-backup --run <id>      # run one plan and exit (used by the timers)
maze-backup --run-all       # run every enabled plan and exit
maze-backup --version
```

## Development

```bash
sudo pacman -S restic rclone python-pyqt6
python3 main.py
```

| Test | What it checks | Needs |
|---|---|---|
| `tests/test_core.py` | schedules, repository strings, input validation | — |
| `tests/test_i18n_keys.py` | English and Turkish texts are complete and match | — |
| `tests/test_engine_local.py` | backup, versions, restore end to end | restic |
| `tests/test_restore_elsewhere.py` | restore on a second, empty home with only the password | restic |
| `tests/test_filters.py` | hidden-file, cache and size filters against a real snapshot | restic |
| `tests/test_separate_folders.py` | one folder per backup; no joining someone else's repository | restic |
| `tests/test_remove_while_busy.py` | removing a backup while it is running | restic |
| `tests/test_dialog_fit.py` | every dialog shows all of its text, in both languages | — |
| `tests/test_backend_fixes.py` | regression tests from the backend security review | restic, ssh |

Every test runs in a throw-away home folder and never touches your own
backups, keyring or timers. Run Qt tests with `QT_QPA_PLATFORM=offscreen`
when there is no display. `python3 tools/make_logo.py` re-renders the icon
set.

The interface is in **English** by default, with **Turkish** available in
Settings. All texts live in `maze_backup/gui/i18n.py`.

## Credits

- [restic](https://restic.net), which does the real work (BSD-2-Clause)
- [rclone](https://rclone.org) for Nextcloud and Google Drive (MIT)
- [Phosphor Icons](https://phosphoricons.com) (MIT, see `maze_backup/gui/phosphor/LICENSE`)

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
