"""Maze Backup — encrypted backups for Maze Linux.

Every file is encrypted on this machine (restic, AES-256) before it is written
to the destination: a USB stick or external disk, rsync.net, a Nextcloud
server, Google Drive or any SFTP server.
"""

__version__ = "1.0.0"
APP_ID = "maze-backup"
APP_NAME = "Maze Backup"
