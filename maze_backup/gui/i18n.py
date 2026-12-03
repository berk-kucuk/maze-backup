"""English (default) and Turkish text. Pure Python (no Qt), so the command line and the
systemd timer can use it too."""

from __future__ import annotations

import time
from datetime import datetime

_lang = {"code": ""}


LANGUAGES = (("en", "English"), ("tr", "Türkçe"))


def set_language(code: str) -> None:
    """English unless Turkish is chosen in Settings; the system locale does
    not change the language."""
    _lang["code"] = "tr" if code == "tr" else "en"


def language() -> str:
    if not _lang["code"]:
        pref = "en"
        try:
            from ..config import Store
            pref = Store().settings.language
        except Exception:  # noqa: BLE001 — text must never fail to load
            pass
        set_language(pref)
    return _lang["code"]


def tr(key: str, **kw) -> str:
    table = TR if language() == "tr" else EN
    text = table.get(key) or EN.get(key) or key
    return text.format(**kw) if kw else text


# ── formatting ───────────────────────────────────────────────────────────────

def size(n: float | int | None) -> str:
    if n is None:
        return "—"
    n = float(n)
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    i = 0
    while n >= 1000 and i < len(units) - 1:
        n /= 1000
        i += 1
    s = f"{n:.0f}" if i == 0 or n >= 100 else f"{n:.1f}"
    if language() == "tr":
        s = s.replace(".", ",")
    return f"{s} {units[i]}"


def ago(ts: float | None) -> str:
    if not ts:
        return tr("never")
    d = time.time() - ts
    if d < 60:
        return tr("just_now")
    if d < 3600:
        return tr("min_ago", n=int(d // 60))
    if d < 86400:
        return tr("hour_ago", n=int(d // 3600))
    if d < 86400 * 30:
        return tr("day_ago", n=int(d // 86400))
    return when(ts, date_only=True)


def duration(sec: float | None) -> str:
    if sec is None:
        return "—"
    sec = int(sec)
    if sec < 60:
        return tr("dur_s", s=sec)
    if sec < 3600:
        return tr("dur_ms", m=sec // 60, s=sec % 60)
    return tr("dur_hm", h=sec // 3600, m=(sec % 3600) // 60)


def month_name(m: int) -> str:
    return (MONTHS_TR if language() == "tr" else MONTHS_EN)[m - 1]


def weekday_name(i: int) -> str:
    return (DAYS_TR if language() == "tr" else DAYS_EN)[i % 7]


def when(ts: float | None, date_only: bool = False) -> str:
    if not ts:
        return "—"
    dt = datetime.fromtimestamp(ts)
    now = datetime.now()
    hm = dt.strftime("%H:%M")
    if not date_only:
        if dt.date() == now.date():
            return tr("today_at", t=hm)
        if (now.date() - dt.date()).days == 1:
            return tr("yesterday_at", t=hm)
        if (dt.date() - now.date()).days == 1:
            return tr("tomorrow_at", t=hm)
    base = f"{dt.day} {month_name(dt.month)}"
    if dt.year != now.year:
        base += f" {dt.year}"
    return base if date_only else f"{base}, {hm}"


def error_text(code: str) -> str:
    return tr(f"err_{code}") if f"err_{code}" in EN else tr("err_failed")


MONTHS_TR = ("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara")
MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DAYS_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
DAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


EN: dict[str, str] = {
    # navigation
    "nav_overview": "Overview",
    "nav_restore": "Restore",
    "nav_activity": "Activity",
    "nav_settings": "Settings",
    "tagline": "ENCRYPTED BACKUP",
    "engine_ok": "Encryption engine ready",
    "engine_missing": "restic is not installed",
    "engine_ver": "restic {v} · AES-256",

    # overview
    "ov_title": "Overview",
    "ov_sub": "Your files, encrypted before they leave this computer.",
    "new_plan": "New backup",
    "hero_none_title": "Nothing is backed up yet",
    "hero_none_text": "Create a backup plan: choose your folders and where they should go. "
                      "Everything is encrypted on this computer first.",
    "hero_ok_title": "Everything is backed up",
    "hero_ok_text": "Last backup {when}. Your backups are encrypted with AES-256.",
    "hero_running_title": "Backing up…",
    "hero_running_text": "You can keep working; the backup runs in the background.",
    "hero_warn_title": "Some backups are not up to date",
    "hero_warn_text": "{n} plan(s) need attention.",
    "hero_error_title": "A backup failed",
    "hero_error_text": "{name}: {reason}",
    "backup_all": "Back up everything now",
    "create_first": "Create your first backup",
    "stat_plans": "Backup plans",
    "stat_last": "Last backup",
    "stat_month": "Successful backups (30 days)",
    "stat_enc": "Encryption",
    "plans_title": "BACKUP PLANS",

    # plan card
    "st_running": "Backing up",
    "st_ok": "Up to date",
    "st_stale": "Overdue",
    "st_never": "Not backed up yet",
    "st_error": "Failed",
    "st_disk": "Disk not connected",
    "st_paused": "Paused",
    "last_backup": "Last backup: {when}",
    "next_backup": "Next: {when}",
    "sched_failed": "Scheduled backups are not set up: the system did not accept the timer, so "
                    "this backup only runs when you start it. Pause and resume the backup to try again.",
    "config_broken_title": "Settings could not be read",
    "config_broken": "Maze Backup could not read its settings file and started fresh. Nothing was "
                     "deleted — the old file was kept as {path}.",
    "on_connect_hint": "When the disk is plugged in",
    "manual_only": "Manual only",
    "backup_now": "Back Up Now",
    "stop": "Stop",
    "restore": "Restore",
    "edit": "Edit",
    "verify": "Verify backup",
    "pause": "Pause schedule",
    "resume": "Resume schedule",
    "delete": "Delete plan",
    "change_password_saved": "Forget saved password",
    "save_password": "Save password in keyring",
    "ph_connect": "Connecting…",
    "ph_backup": "Encrypting and uploading…",
    "ph_forget": "Applying retention policy…",
    "ph_prune": "Removing old versions…",
    "ph_check": "Verifying a sample of the backup…",
    "progress_line": "{pct}% · {done} of {total}",
    "progress_eta": "about {t} left",
    "progress_files": "{n} files",
    "partial_warn": "Some files could not be read",
    "done_ok": "Backup finished: {new} new, {changed} changed, {added} uploaded",
    "done_fail": "Backup failed: {reason}",

    # errors
    "err_failed": "Something went wrong",
    "err_wrong-password": "Wrong encryption password",
    "err_no-repo": "No backup found at the destination",
    "err_locked": "The backup is in use by another computer",
    "err_auth": "The server refused the login",
    "err_disk-full": "The destination is full",
    "err_unreachable": "The destination cannot be reached (network?)",
    "err_missing-rclone": "rclone is not installed",
    "err_missing-restic": "restic is not installed",
    "err_need-password": "The encryption password is needed",
    "err_busy": "This backup is already running",
    "err_cancelled": "Stopped",
    "err_no-sources": "None of the selected folders exist",
    "err_disk-missing": "The backup disk is not connected",
    "err_folder-missing": "The backup folder does not exist",
    "err_nextcloud-password": "The Nextcloud app password is missing from the keyring",
    "err_check-failed": "Verification found a problem in the backup",

    # wizard
    "wiz_title_new": "New backup",
    "wiz_title_edit": "Edit backup",
    "step_source": "What to back up",
    "step_target": "Where to back up",
    "step_connect": "Connect",
    "step_encrypt": "Encryption",
    "step_schedule": "Schedule",
    "back": "Back",
    "next": "Next",
    "cancel": "Cancel",
    "create": "Create backup",
    "save": "Save",
    "close": "Close",
    "src_head": "What do you want to back up?",
    "src_sub": "Choose the folders to keep safe. You can change this later.",
    "plan_name": "Name",
    "plan_name_ph": "e.g. My documents",
    "folders_common": "COMMON FOLDERS",
    "folders_custom": "OTHER FOLDERS",
    "f_home": "Whole home folder",
    "f_docs": "Documents",
    "f_pics": "Pictures",
    "f_desktop": "Desktop",
    "f_music": "Music",
    "f_videos": "Videos",
    "f_downloads": "Downloads",
    "add_folder": "Add folder…",
    "remove": "Remove",
    "skip_caches": "Skip caches, trash and temporary files",
    "excludes": "Also skip (one pattern per line)",
    "excludes_ph": "*.iso\n~/VirtualBox VMs",
    "need_source": "Choose at least one folder.",
    "need_name": "Give the backup a name.",
    "tgt_head": "Where should the backup go?",
    "tgt_sub": "Wherever it goes, it is encrypted first. Not even the storage provider can read it.",
    "t_local": "USB stick or external disk",
    "t_local_d": "A drive plugged into this computer, or any folder.",
    "t_rsyncnet": "rsync.net",
    "t_rsyncnet_d": "Swiss cloud storage over SSH, made for backups.",
    "t_nextcloud": "Nextcloud",
    "t_nextcloud_d": "Your own or your provider's Nextcloud server.",
    "t_gdrive": "Google Drive",
    "t_gdrive_d": "Your Google account. Maze Backup sees only its own folder.",
    "t_sftp": "SFTP server",
    "t_sftp_d": "Any server you can log in to with SSH.",
    "need_target": "Choose a destination.",
    "c_local_head": "Choose the disk",
    "c_local_sub": "Plug in the USB stick or external disk. Maze Backup recognises it "
                   "whatever name it gets, and can back up as soon as it is plugged in.",
    "refresh": "Refresh",
    "no_drives": "No removable disk found. Plug one in and press Refresh, or choose a folder.",
    "choose_folder": "Use a folder instead…",
    "drive_free": "{free} free of {size}",
    "drive_unmounted": "not mounted — it will be mounted automatically",
    "folder_in": "Folder on the disk",
    "need_drive": "Choose a disk or a folder.",
    "c_ssh_head_rsyncnet": "Connect to rsync.net",
    "c_ssh_head_sftp": "Connect to your server",
    "c_ssh_sub": "Maze Backup logs in with its own SSH key. Enter your account password "
                 "once to install the key; it is not stored.",
    "c_rsync_hint": "Your username and host are in the rsync.net welcome e-mail "
                    "(e.g. <b>zh1234</b> and <b>zh1234.rsync.net</b>).",
    "username": "Username",
    "host": "Server",
    "port": "Port",
    "remote_path": "Folder on the server",
    "account_password": "Account password (only to install the key)",
    "hk_head": "Server identity",
    "hk_check": "Check server identity",
    "hk_compare_rsyncnet": "Compare these fingerprints with the ones rsync.net publishes for your "
                           "server. If they differ, someone may be between you and the server — "
                           "stop and do not enter your password.",
    "hk_compare_sftp": "Compare these fingerprints with the ones your server's administrator or "
                       "provider gives you. If they differ, someone may be between you and the "
                       "server — stop and do not enter your password.",
    "hk_agree": "A fingerprint matches — trust this server",
    "hk_trusted": "Server identity confirmed",
    "hk_failed": "Could not get the server's identity: {e}",
    "hk_first": "Check and confirm the server's identity first.",
    "install_key": "Install key",
    "test_conn": "Test connection",
    "key_installed": "Key installed — connection works.",
    "key_failed": "Could not install the key: {e}",
    "conn_ok": "Connection works.",
    "conn_fail": "Connection failed: {e}",
    "pubkey": "Public key (to add it by hand)",
    "copy": "Copy",
    "copied": "Copied",
    "need_conn": "Test the connection first.",
    "c_nc_head": "Connect to Nextcloud",
    "c_nc_sub": "Use an app password, not your login password: in Nextcloud open "
                "Settings → Security → Devices &amp; sessions → Create new app password.",
    "server_url": "Server address",
    "app_password": "App password",
    "c_gd_head": "Connect Google Drive",
    "c_gd_sub": "Sign in with Google in your browser. Maze Backup asks only for access "
                "to the files it creates itself, never to the rest of your Drive.",
    "gd_signin": "Sign in with Google",
    "gd_waiting": "Waiting for you to finish signing in in the browser…",
    "gd_ok": "Google Drive is connected.",
    "gd_fail": "Google sign-in did not finish.",
    "drive_folder": "Folder in Drive",
    "enc_head": "Set the encryption password",
    "enc_sub": "Your files are encrypted with AES-256 on this computer before they are "
               "sent. Only this password can open them.",
    "enc_mode_new": "Create a new encrypted backup",
    "enc_mode_existing": "I already have a Maze Backup backup here (connect to it)",
    "password": "Password",
    "password_again": "Password again",
    "generate": "Generate a strong password",
    "strength_0": "Very weak",
    "strength_1": "Weak",
    "strength_2": "Fair",
    "strength_3": "Strong",
    "strength_4": "Very strong",
    "keep_in_keyring": "Remember the password in the system keyring (needed for automatic backups)",
    "enc_warning": "<b>If you lose this password, nobody can recover your backup — "
                   "not even us.</b> Write it down or keep it in a password manager.",
    "enc_confirm": "I have stored the password somewhere safe",
    "pw_mismatch": "The passwords do not match.",
    "pw_short": "Use at least 10 characters.",
    "pw_confirm_needed": "Confirm that you stored the password.",
    "sch_head": "When should it back up?",
    "sch_sub": "Scheduled backups also run when Maze Backup is closed. A missed backup "
               "runs as soon as the computer is on again.",
    "sch_manual": "Only when I start it",
    "sch_hourly": "Every hour",
    "sch_daily": "Every day",
    "sch_weekly": "Every week",
    "at_time": "at",
    "on_day": "on",
    "sch_on_connect": "Also back up as soon as this disk is plugged in",
    "sch_ac_only": "Skip scheduled backups on battery power",
    "keep_head": "KEEP OLD VERSIONS",
    "keep_sub": "Older versions let you get back a file as it was weeks or months ago. "
                "Unchanged data is stored only once.",
    "keep_daily": "daily",
    "keep_weekly": "weekly",
    "keep_monthly": "monthly",
    "keep_yearly": "yearly",
    "keep_forever": "Keep every version forever",
    "first_backup_now": "Start the first backup right away",
    "working_connect": "Connecting to the destination…",
    "working_init": "Creating the encrypted backup…",
    "working_save": "Saving…",
    "wiz_exists_other_pw": "There is already a backup at this destination with a different "
                           "password. Choose another folder, or select “I already have a "
                           "backup here” and enter its password.",
    "wiz_not_found": "No Maze Backup backup was found at this destination.",
    "wiz_done": "The backup is ready.",

    # password prompt
    "pw_prompt_title": "Encryption password",
    "pw_prompt_text": "Enter the encryption password for “{name}”.",

    # restore
    "rs_title": "Restore",
    "rs_sub": "Get back files from any backup version.",
    "rs_plan": "Backup",
    "rs_versions": "VERSIONS",
    "rs_files": "FILES",
    "rs_load": "Load versions",
    "rs_loading": "Loading versions…",
    "rs_loading_files": "Reading the file list…",
    "rs_no_snap": "No versions yet.",
    "rs_pick": "Choose a version on the left.",
    "rs_search": "Search files…",
    "rs_to_new": "Restore into a new folder",
    "rs_to_orig": "Restore to the original location (replaces current files)",
    "rs_start": "Restore selected",
    "rs_nothing": "Tick the files or folders to restore.",
    "rs_done": "Restored {n} files to {path}",
    "rs_open": "Open folder",
    "rs_orig_confirm": "Files at their original location will be replaced by the versions "
                       "from {when}. Continue?",
    "rs_files_count": "{n} files · {size}",
    "rs_select_all": "Select all",
    "rs_no_plans": "Create a backup first; its versions will appear here.",
    "rs_too_many": "Showing the first {n} matches.",
    "rs_default_dir": "Restored",
    "rs_press_load": "Press “Load versions” to see the backup's history.",

    # activity
    "act_title": "Activity",
    "act_sub": "Everything Maze Backup has done.",
    "col_time": "Time",
    "col_plan": "Backup",
    "col_op": "Operation",
    "col_result": "Result",
    "col_detail": "Details",
    "op_backup": "Backup",
    "op_prune": "Clean-up",
    "op_check": "Verification",
    "op_restore": "Restore",
    "res_ok": "Succeeded",
    "res_fail": "Failed",
    "res_warn": "With warnings",
    "all_plans": "All backups",
    "act_empty": "Nothing has happened yet.",
    "det_summary": "{new} new · {changed} changed · {added} uploaded · {dur}",
    "trigger_manual": "started by you",
    "trigger_timer": "scheduled",
    "trigger_connect": "disk plugged in",
    "trigger_auto": "automatic",

    # settings
    "set_title": "Settings",
    "set_sub": "How Maze Backup looks and behaves.",
    "g_look": "Appearance",
    "language": "Language",
    "theme": "Theme",
    "theme_dark": "Dark",
    "theme_light": "Light",
    "g_behaviour": "Behaviour",
    "tray": "Keep running in the tray when the window is closed",
    "tray_hint": "Needed for backing up as soon as a disk is plugged in.",
    "autostart": "Start in the tray when I log in",
    "notify": "Notifications",
    "notify_all": "Every backup",
    "notify_errors": "Only problems",
    "notify_never": "Never",
    "g_network": "Network",
    "limit_up": "Upload limit",
    "limit_down": "Download limit",
    "unlimited": "Unlimited",
    "g_integrity": "Integrity",
    "check_every": "Verify a sample of each backup every",
    "days": " days",
    "never_check": "Never",
    "g_engine": "Engine",
    "engine_restic": "restic (encryption and storage)",
    "engine_rclone": "rclone (Nextcloud and Google Drive)",
    "not_installed": "not installed",
    "install_hint": "Install with: sudo pacman -S restic rclone",
    "g_about": "About",
    "about_text": "Maze Backup {v} — part of Maze Linux. Encryption by restic "
                  "(AES-256-CTR with Poly1305-AES authentication, scrypt key derivation).",

    # tray / misc
    "tray_open": "Open Maze Backup",
    "tray_quit": "Quit",
    "tray_still_running": "Maze Backup keeps running in the tray.",
    "notify_ok_title": "Backup finished",
    "notify_ok_body": "“{name}” was backed up.",
    "notify_fail_title": "Backup failed",
    "notify_fail_body": "“{name}”: {reason}",
    "notify_disk_title": "Backup disk connected",
    "notify_disk_body": "Backing up “{name}”…",
    "confirm_delete_title": "Delete backup plan",
    "confirm_delete": "Delete the plan “{name}”?\n\nThe backed-up data stays at the destination "
                      "and can be connected to again with its password.",
    "confirm_quit_running": "A backup is running. Stop it and quit?",
    "verify_ok": "“{name}” verified: no problems found.",
    "verify_fail": "Verification of “{name}” failed: {reason}",
    "verifying": "Verifying “{name}”…",
    "missing_restic_banner": "The encryption engine (restic) is not installed, so nothing "
                             "can be backed up yet. Install it with "
                             "<b>sudo pacman -S restic rclone</b>.",
    "missing_rclone_banner": "rclone is needed for Nextcloud and Google Drive: "
                             "<b>sudo pacman -S rclone</b>.",
    "never": "never",
    "just_now": "just now",
    "min_ago": "{n} min ago",
    "hour_ago": "{n} h ago",
    "day_ago": "{n} days ago",
    "today_at": "today {t}",
    "yesterday_at": "yesterday {t}",
    "tomorrow_at": "tomorrow {t}",
    "dur_s": "{s} s",
    "dur_ms": "{m} min {s} s",
    "dur_hm": "{h} h {m} min",
    # ── redesigned interface ──
    "side_backups": "Backups",
    "side_restore": "Restore from another backup",
    "side_running_pct": "Backing up · {pct}%",
    "welcome_title": "Back up this computer",
    "welcome_text": "Maze Backup encrypts your files on this computer before they go anywhere — "
                    "a USB disk, rsync.net, Nextcloud, Google Drive or your own server. Only your "
                    "password can open them again.",
    "welcome_new": "Set up a backup",
    "welcome_new_d": "Choose folders and where the encrypted copy should go.",
    "welcome_restore": "Restore from an existing backup",
    "welcome_restore_d": "Connect a backup made earlier or on another computer and get your files back.",
    "wiz_title_attach": "Restore from a backup",
    "att_tgt_head": "Where is the backup?",
    "att_tgt_sub": "Choose where the existing Maze Backup backup is stored. It is only read, "
                   "never changed.",
    "att_pw_head": "Enter the encryption password",
    "att_pw_sub": "The password that was set when this backup was created. Your files are "
                  "decrypted here, on this computer — the server never sees them unencrypted.",
    "keep_in_keyring_restore": "Remember the password in the system keyring",
    "attach_connect": "Connect",
    "restore_only": "Restore only",
    "restore_only_status": "Connected for restoring — nothing from this computer is written to it",
    "confirm_delete_restore": "Disconnect “{name}”?\n\nThe backup itself is not touched and can be "
                              "connected again with its password.",
    "tab_versions": "Versions",
    "tab_activity": "Activity",
    "tab_settings": "Settings",
    "backed_up_ago": "Backed up {when}",
    "st_error_line": "Last backup failed: {reason}",
    "sched_daily": "Every day at {t}",
    "sched_weekly": "Every {d} at {t}",
    "of_size": "{done} of {total}",
    "today": "Today",
    "yesterday": "Yesterday",
    "this_week": "This week",
    "col_name": "Name",
    "col_size": "Size",
    "col_modified": "Modified",
    "rs_files_of": "Files · {when}",
    "rs_restore_all": "Restore this version",
    "rs_restore_some": "Restore {n} selected",
    "rs_selected": "{n} selected",
    "rs_what": "Restore {what} from the version of {when}.",
    "rs_what_all": "everything",
    "rs_what_some": "the selected items ({n})",
    "rs_orig_hint": "Files that exist now are replaced by the backed-up version.",
    "rs_working": "Downloading and decrypting…",
    "choose": "Choose…",
    "open_folder": "Open as folder",
    "open_folder_tip": "Opens the backup as a read-only folder in your file manager. Files are "
                       "downloaded and decrypted on this computer as you open them.",
    "opening_folder": "Opening…",
    "close_folder": "Close folder",
    "open_folder_failed": "The backup could not be opened as a folder (is FUSE available?).",
    "plan_name_title": "Name",
    "folders_title": "Folders",
    "folders_sub": "What this backup includes.",
    "keep_title": "Old versions",
    "enc_title": "Encryption password",
    "enc_sub_settings": "Everything is encrypted with AES-256 before it leaves this computer.",
    "pw_saved": "The password is kept in the system keyring, so scheduled backups run on their own.",
    "pw_not_saved": "The password is not stored; it is asked for when needed. Scheduled backups "
                    "cannot run without it.",
    "verify_sub": "Reads back part of the stored data and checks that it decrypts correctly.",
    "verify_now": "Verify now",
    "remove_title": "Remove",
    "remove_sub": "Removes this backup from Maze Backup. The backed-up data stays where it is "
                  "and can be connected again with its password.",
    "remove_plan": "Remove backup",
    "save_changes": "Save changes",
    "revert": "Discard",
    "unsaved": "Unsaved changes",
    "limit_hint": "Useful on slow connections; 0 means unlimited.",
    "check_hint": "Re-reads a small sample of each backup and checks it decrypts correctly.",
    "locked_text": "This backup is encrypted. Enter its password to see its versions.",
    "n_versions": "{n} versions",
    "stop_and_quit": "Stop and quit",
    "folder_title": "Folder for this backup",
    "folder_hint": "Every backup gets a folder of its own at the destination, so backups never "
                   "mix. Use / for subfolders, e.g. MazeBackup/Documents.",
    "folder_title_attach": "Folder where the backup is",
    "folder_hint_attach": "The folder that was chosen when this backup was created, e.g. "
                          "MazeBackup/Documents.",
    "folder_ph": "MazeBackup/Documents",
    "folder_preview": "Stored at: {where}",
    "need_folder": "Enter a folder name for this backup.",
    "bad_folder": "That folder name is not usable (“..” is not allowed).",
    "folder_in_use": "The backup “{name}” already uses this folder. Choose another name.",
    "wiz_exists_here": "There is already a backup in this folder. Choose another folder name — or, to "
                       "use that backup, connect to it with “Restore from another backup”.",
    "filters_title": "What to leave out",
    "filters_sub": "Filters decide what is skipped inside the folders above.",
    "skip_hidden": "Skip hidden files and folders",
    "skip_hidden_hint": "Items whose name starts with a dot, directly inside your home folder — "
                        "app settings, caches, browser profiles, game data. Folders you choose "
                        "yourself, like a project with its .git, keep their hidden files.",
    "keep_anyway": "Back these up anyway",
    "hk_ssh": "SSH keys",
    "hk_gnupg": "GPG keys",
    "hk_config": "App settings",
    "hk_local": "App data",
    "hk_mozilla": "Firefox profile",
    "hk_thunderbird": "Thunderbird mail",
    "add_hidden": "Add",
    "add_hidden_ph": "Other, e.g. .password-store",
    "add_hidden_bad": "Enter a hidden folder name that starts with a dot, like .password-store.",
    "skip_caches_hint": "Browser and app caches, the trash, node_modules, __pycache__, "
                        "half-downloaded files.",
    "max_size": "Skip files larger than",
    "max_size_none": "No limit",
    "excludes_hint": "One pattern per line. A full path skips one folder (~/VirtualBox VMs); "
                     "a name skips it everywhere (node_modules); * matches anything (*.iso).",
    "preview_btn": "Show what will be backed up",
    "preview_running": "Counting…",
    "preview_counting": "Counting… {n} files so far",
    "preview_result": "With these filters, a backup takes {n} files ({size}). Nothing was written.",
    "preview_missing": "Not found: {paths}.",
    "latest": "Latest",
    "ph_backup_short": "Encrypting and uploading",
    "step_target_attach": "Where the backup is",
    "step_encrypt_attach": "Password",
    "pw_saved_restore": "The password is kept in the system keyring.",
    "pw_not_saved_restore": "The password is not stored; it is asked for when you open this backup.",
    "locked_files": "Locked",
    "unlock": "Enter password",
}

TR: dict[str, str] = {
    "nav_overview": "Genel Bakış",
    "nav_restore": "Geri Yükle",
    "nav_activity": "Etkinlik",
    "nav_settings": "Ayarlar",
    "tagline": "ŞİFRELİ YEDEKLEME",
    "engine_ok": "Şifreleme motoru hazır",
    "engine_missing": "restic yüklü değil",
    "engine_ver": "restic {v} · AES-256",

    "ov_title": "Genel Bakış",
    "ov_sub": "Dosyalarınız bu bilgisayardan çıkmadan önce şifrelenir.",
    "new_plan": "Yeni yedek",
    "hero_none_title": "Henüz hiçbir şey yedeklenmedi",
    "hero_none_text": "Bir yedek planı oluşturun: klasörlerinizi ve nereye gideceklerini seçin. "
                      "Her şey önce bu bilgisayarda şifrelenir.",
    "hero_ok_title": "Her şey yedekli",
    "hero_ok_text": "Son yedek {when}. Yedekleriniz AES-256 ile şifreli.",
    "hero_running_title": "Yedekleniyor…",
    "hero_running_text": "Çalışmaya devam edebilirsiniz; yedekleme arka planda sürüyor.",
    "hero_warn_title": "Bazı yedekler güncel değil",
    "hero_warn_text": "{n} plan ilgilenmenizi bekliyor.",
    "hero_error_title": "Bir yedekleme başarısız oldu",
    "hero_error_text": "{name}: {reason}",
    "backup_all": "Şimdi her şeyi yedekle",
    "create_first": "İlk yedeğinizi oluşturun",
    "stat_plans": "Yedek planı",
    "stat_last": "Son yedek",
    "stat_month": "Başarılı yedek (30 gün)",
    "stat_enc": "Şifreleme",
    "plans_title": "YEDEK PLANLARI",

    "st_running": "Yedekleniyor",
    "st_ok": "Güncel",
    "st_stale": "Gecikti",
    "st_never": "Henüz yedeklenmedi",
    "st_error": "Başarısız",
    "st_disk": "Disk bağlı değil",
    "st_paused": "Duraklatıldı",
    "last_backup": "Son yedek: {when}",
    "next_backup": "Sonraki: {when}",
    "sched_failed": "Zamanlanmış yedekleme kurulamadı: sistem zamanlayıcıyı kabul etmedi, bu yüzden "
                    "bu yedekleme yalnızca siz başlattığınızda çalışır. Tekrar denemek için yedeklemeyi "
                    "duraklatıp sürdürün.",
    "config_broken_title": "Ayarlar okunamadı",
    "config_broken": "Maze Backup ayar dosyasını okuyamadı ve temiz başladı. Hiçbir şey silinmedi — "
                     "eski dosya {path} olarak saklandı.",
    "on_connect_hint": "Disk takıldığında",
    "manual_only": "Yalnızca elle",
    "backup_now": "Şimdi yedekle",
    "stop": "Durdur",
    "restore": "Geri yükle",
    "edit": "Düzenle",
    "verify": "Yedeği doğrula",
    "pause": "Zamanlamayı duraklat",
    "resume": "Zamanlamayı sürdür",
    "delete": "Planı sil",
    "change_password_saved": "Kayıtlı parolayı unut",
    "save_password": "Parolayı anahtarlığa kaydet",
    "ph_connect": "Bağlanılıyor…",
    "ph_backup": "Şifreleniyor ve gönderiliyor…",
    "ph_forget": "Saklama kuralı uygulanıyor…",
    "ph_prune": "Eski sürümler temizleniyor…",
    "ph_check": "Yedeğin bir kısmı doğrulanıyor…",
    "progress_line": "%{pct} · {done} / {total}",
    "progress_eta": "yaklaşık {t} kaldı",
    "progress_files": "{n} dosya",
    "partial_warn": "Bazı dosyalar okunamadı",
    "done_ok": "Yedekleme bitti: {new} yeni, {changed} değişen, {added} gönderildi",
    "done_fail": "Yedekleme başarısız: {reason}",

    "err_failed": "Bir şeyler ters gitti",
    "err_wrong-password": "Şifreleme parolası yanlış",
    "err_no-repo": "Hedefte yedek bulunamadı",
    "err_locked": "Yedek başka bir bilgisayar tarafından kullanılıyor",
    "err_auth": "Sunucu girişi reddetti",
    "err_disk-full": "Hedefte yer kalmadı",
    "err_unreachable": "Hedefe ulaşılamıyor (ağ bağlantısı?)",
    "err_missing-rclone": "rclone yüklü değil",
    "err_missing-restic": "restic yüklü değil",
    "err_need-password": "Şifreleme parolası gerekiyor",
    "err_busy": "Bu yedekleme zaten çalışıyor",
    "err_cancelled": "Durduruldu",
    "err_no-sources": "Seçilen klasörlerin hiçbiri mevcut değil",
    "err_disk-missing": "Yedek diski bağlı değil",
    "err_folder-missing": "Yedek klasörü bulunamadı",
    "err_nextcloud-password": "Nextcloud uygulama parolası anahtarlıkta yok",
    "err_check-failed": "Doğrulama yedekte bir sorun buldu",

    "wiz_title_new": "Yeni yedek",
    "wiz_title_edit": "Yedeği düzenle",
    "step_source": "Ne yedeklenecek",
    "step_target": "Nereye yedeklenecek",
    "step_connect": "Bağlantı",
    "step_encrypt": "Şifreleme",
    "step_schedule": "Zamanlama",
    "back": "Geri",
    "next": "İleri",
    "cancel": "Vazgeç",
    "create": "Yedeği oluştur",
    "save": "Kaydet",
    "close": "Kapat",
    "src_head": "Neleri yedeklemek istiyorsunuz?",
    "src_sub": "Güvende tutmak istediğiniz klasörleri seçin. Bunu daha sonra değiştirebilirsiniz.",
    "plan_name": "Ad",
    "plan_name_ph": "ör. Belgelerim",
    "folders_common": "SIK KULLANILAN KLASÖRLER",
    "folders_custom": "DİĞER KLASÖRLER",
    "f_home": "Tüm ev klasörü",
    "f_docs": "Belgeler",
    "f_pics": "Resimler",
    "f_desktop": "Masaüstü",
    "f_music": "Müzik",
    "f_videos": "Videolar",
    "f_downloads": "İndirilenler",
    "add_folder": "Klasör ekle…",
    "remove": "Kaldır",
    "skip_caches": "Önbellekleri, çöp kutusunu ve geçici dosyaları atla",
    "excludes": "Bunları da atla (her satıra bir kalıp)",
    "excludes_ph": "*.iso\n~/VirtualBox VMs",
    "need_source": "En az bir klasör seçin.",
    "need_name": "Yedeğe bir ad verin.",
    "tgt_head": "Yedek nereye gitsin?",
    "tgt_sub": "Nereye giderse gitsin önce şifrelenir. Depolama sağlayıcısı bile içeriği okuyamaz.",
    "t_local": "USB bellek veya harici disk",
    "t_local_d": "Bu bilgisayara takılı bir sürücü ya da herhangi bir klasör.",
    "t_rsyncnet": "rsync.net",
    "t_rsyncnet_d": "Yedekleme için tasarlanmış, SSH ile çalışan İsviçre bulut depolaması.",
    "t_nextcloud": "Nextcloud",
    "t_nextcloud_d": "Kendi Nextcloud sunucunuz ya da sağlayıcınızınki.",
    "t_gdrive": "Google Drive",
    "t_gdrive_d": "Google hesabınız. Maze Backup yalnızca kendi klasörünü görür.",
    "t_sftp": "SFTP sunucusu",
    "t_sftp_d": "SSH ile giriş yapabildiğiniz herhangi bir sunucu.",
    "need_target": "Bir hedef seçin.",
    "c_local_head": "Diski seçin",
    "c_local_sub": "USB belleği veya harici diski takın. Maze Backup diski hangi adla bağlanırsa "
                   "bağlansın tanır ve takıldığı anda yedekleme yapabilir.",
    "refresh": "Yenile",
    "no_drives": "Çıkarılabilir disk bulunamadı. Bir disk takıp Yenile'ye basın ya da bir klasör seçin.",
    "choose_folder": "Bunun yerine bir klasör kullan…",
    "drive_free": "{size} alanın {free} kadarı boş",
    "drive_unmounted": "bağlı değil — otomatik olarak bağlanacak",
    "folder_in": "Disk üzerindeki klasör",
    "need_drive": "Bir disk ya da klasör seçin.",
    "c_ssh_head_rsyncnet": "rsync.net'e bağlanın",
    "c_ssh_head_sftp": "Sunucunuza bağlanın",
    "c_ssh_sub": "Maze Backup kendi SSH anahtarıyla giriş yapar. Anahtarı yüklemek için hesap "
                 "parolanızı bir kez girin; parola saklanmaz.",
    "c_rsync_hint": "Kullanıcı adınız ve sunucunuz rsync.net hoş geldin e-postasında yazar "
                    "(ör. <b>zh1234</b> ve <b>zh1234.rsync.net</b>).",
    "username": "Kullanıcı adı",
    "host": "Sunucu",
    "port": "Port",
    "remote_path": "Sunucudaki klasör",
    "account_password": "Hesap parolası (yalnızca anahtarı yüklemek için)",
    "hk_head": "Sunucu kimliği",
    "hk_check": "Sunucu kimliğini denetle",
    "hk_compare_rsyncnet": "Bu parmak izlerini rsync.net'in sunucunuz için yayımladıklarıyla "
                           "karşılaştırın. Farklıysa araya biri girmiş olabilir — durun ve "
                           "parolanızı girmeyin.",
    "hk_compare_sftp": "Bu parmak izlerini sunucu yöneticinizin ya da sağlayıcınızın verdikleriyle "
                       "karşılaştırın. Farklıysa araya biri girmiş olabilir — durun ve "
                       "parolanızı girmeyin.",
    "hk_agree": "Bir parmak izi eşleşiyor — bu sunucuya güven",
    "hk_trusted": "Sunucu kimliği doğrulandı",
    "hk_failed": "Sunucunun kimliği alınamadı: {e}",
    "hk_first": "Önce sunucunun kimliğini denetleyip onaylayın.",
    "install_key": "Anahtarı yükle",
    "test_conn": "Bağlantıyı test et",
    "key_installed": "Anahtar yüklendi, bağlantı çalışıyor.",
    "key_failed": "Anahtar yüklenemedi: {e}",
    "conn_ok": "Bağlantı çalışıyor.",
    "conn_fail": "Bağlantı kurulamadı: {e}",
    "pubkey": "Açık anahtar (elle eklemek için)",
    "copy": "Kopyala",
    "copied": "Kopyalandı",
    "need_conn": "Önce bağlantıyı test edin.",
    "c_nc_head": "Nextcloud'a bağlanın",
    "c_nc_sub": "Giriş parolanızı değil, bir uygulama parolası kullanın: Nextcloud'da "
                "Ayarlar → Güvenlik → Cihazlar ve oturumlar → Yeni uygulama parolası oluştur.",
    "server_url": "Sunucu adresi",
    "app_password": "Uygulama parolası",
    "c_gd_head": "Google Drive'ı bağlayın",
    "c_gd_sub": "Tarayıcınızda Google ile oturum açın. Maze Backup yalnızca kendi oluşturduğu "
                "dosyalara erişim ister, Drive'ınızın geri kalanına asla.",
    "gd_signin": "Google ile oturum aç",
    "gd_waiting": "Tarayıcıda oturum açmayı bitirmeniz bekleniyor…",
    "gd_ok": "Google Drive bağlandı.",
    "gd_fail": "Google oturum açma işlemi tamamlanmadı.",
    "drive_folder": "Drive'daki klasör",
    "enc_head": "Şifreleme parolasını belirleyin",
    "enc_sub": "Dosyalarınız gönderilmeden önce bu bilgisayarda AES-256 ile şifrelenir. "
               "Onları yalnızca bu parola açabilir.",
    "enc_mode_new": "Yeni bir şifreli yedek oluştur",
    "enc_mode_existing": "Burada zaten bir Maze Backup yedeğim var (ona bağlan)",
    "password": "Parola",
    "password_again": "Parola tekrar",
    "generate": "Güçlü bir parola oluştur",
    "strength_0": "Çok zayıf",
    "strength_1": "Zayıf",
    "strength_2": "Orta",
    "strength_3": "Güçlü",
    "strength_4": "Çok güçlü",
    "keep_in_keyring": "Parolayı sistem anahtarlığında hatırla (otomatik yedekleme için gerekli)",
    "enc_warning": "<b>Bu parolayı kaybederseniz yedeğinizi kimse kurtaramaz, biz bile.</b> "
                   "Bir yere yazın ya da bir parola yöneticisinde saklayın.",
    "enc_confirm": "Parolayı güvenli bir yere kaydettim",
    "pw_mismatch": "Parolalar eşleşmiyor.",
    "pw_short": "En az 10 karakter kullanın.",
    "pw_confirm_needed": "Parolayı kaydettiğinizi onaylayın.",
    "sch_head": "Ne zaman yedeklensin?",
    "sch_sub": "Zamanlanmış yedekler Maze Backup kapalıyken de çalışır. Kaçırılan bir yedek, "
               "bilgisayar yeniden açıldığında hemen alınır.",
    "sch_manual": "Yalnızca ben başlattığımda",
    "sch_hourly": "Her saat",
    "sch_daily": "Her gün",
    "sch_weekly": "Her hafta",
    "at_time": "saat",
    "on_day": "gün",
    "sch_on_connect": "Bu disk takılır takılmaz da yedekle",
    "sch_ac_only": "Pille çalışırken zamanlanmış yedekleme yapma",
    "keep_head": "ESKİ SÜRÜMLERİ SAKLA",
    "keep_sub": "Eski sürümler sayesinde bir dosyayı haftalar ya da aylar önceki haliyle geri "
                "alabilirsiniz. Değişmeyen veri yalnızca bir kez saklanır.",
    "keep_daily": "günlük",
    "keep_weekly": "haftalık",
    "keep_monthly": "aylık",
    "keep_yearly": "yıllık",
    "keep_forever": "Her sürümü sonsuza kadar sakla",
    "first_backup_now": "İlk yedeği hemen başlat",
    "working_connect": "Hedefe bağlanılıyor…",
    "working_init": "Şifreli yedek oluşturuluyor…",
    "working_save": "Kaydediliyor…",
    "wiz_exists_other_pw": "Bu hedefte farklı bir parolayla oluşturulmuş bir yedek zaten var. "
                           "Başka bir klasör seçin ya da “Burada zaten bir yedeğim var” "
                           "seçeneğini işaretleyip parolasını girin.",
    "wiz_not_found": "Bu hedefte bir Maze Backup yedeği bulunamadı.",
    "wiz_done": "Yedek hazır.",

    "pw_prompt_title": "Şifreleme parolası",
    "pw_prompt_text": "“{name}” için şifreleme parolasını girin.",

    "rs_title": "Geri Yükle",
    "rs_sub": "Dosyalarınızı herhangi bir yedek sürümünden geri alın.",
    "rs_plan": "Yedek",
    "rs_versions": "SÜRÜMLER",
    "rs_files": "DOSYALAR",
    "rs_load": "Sürümleri yükle",
    "rs_loading": "Sürümler yükleniyor…",
    "rs_loading_files": "Dosya listesi okunuyor…",
    "rs_no_snap": "Henüz sürüm yok.",
    "rs_pick": "Soldan bir sürüm seçin.",
    "rs_search": "Dosyalarda ara…",
    "rs_to_new": "Yeni bir klasöre geri yükle",
    "rs_to_orig": "Orijinal konumuna geri yükle (mevcut dosyaların yerine geçer)",
    "rs_start": "Seçilenleri geri yükle",
    "rs_nothing": "Geri yüklenecek dosya veya klasörleri işaretleyin.",
    "rs_done": "{n} dosya şuraya geri yüklendi: {path}",
    "rs_open": "Klasörü aç",
    "rs_orig_confirm": "Orijinal konumdaki dosyalar {when} tarihli sürümle değiştirilecek. "
                       "Devam edilsin mi?",
    "rs_files_count": "{n} dosya · {size}",
    "rs_select_all": "Tümünü seç",
    "rs_no_plans": "Önce bir yedek oluşturun; sürümleri burada görünecek.",
    "rs_too_many": "İlk {n} sonuç gösteriliyor.",
    "rs_default_dir": "Geri Yüklenenler",
    "rs_press_load": "Yedeğin geçmişini görmek için “Sürümleri yükle”ye basın.",

    "act_title": "Etkinlik",
    "act_sub": "Maze Backup'ın yaptığı her şey.",
    "col_time": "Zaman",
    "col_plan": "Yedek",
    "col_op": "İşlem",
    "col_result": "Sonuç",
    "col_detail": "Ayrıntılar",
    "op_backup": "Yedekleme",
    "op_prune": "Temizlik",
    "op_check": "Doğrulama",
    "op_restore": "Geri yükleme",
    "res_ok": "Başarılı",
    "res_fail": "Başarısız",
    "res_warn": "Uyarılarla",
    "all_plans": "Tüm yedekler",
    "act_empty": "Henüz bir şey olmadı.",
    "det_summary": "{new} yeni · {changed} değişen · {added} gönderildi · {dur}",
    "trigger_manual": "sizin başlattığınız",
    "trigger_timer": "zamanlanmış",
    "trigger_connect": "disk takıldı",
    "trigger_auto": "otomatik",

    "set_title": "Ayarlar",
    "set_sub": "Maze Backup'ın görünümü ve davranışı.",
    "g_look": "Görünüm",
    "language": "Dil",
    "theme": "Tema",
    "theme_dark": "Koyu",
    "theme_light": "Açık",
    "g_behaviour": "Davranış",
    "tray": "Pencere kapatılınca sistem tepsisinde çalışmaya devam et",
    "tray_hint": "Disk takıldığı anda yedekleme yapabilmek için gereklidir.",
    "autostart": "Oturum açtığımda tepside başlat",
    "notify": "Bildirimler",
    "notify_all": "Her yedekte",
    "notify_errors": "Yalnızca sorunlarda",
    "notify_never": "Hiçbir zaman",
    "g_network": "Ağ",
    "limit_up": "Gönderme sınırı",
    "limit_down": "İndirme sınırı",
    "unlimited": "Sınırsız",
    "g_integrity": "Bütünlük",
    "check_every": "Her yedeğin bir kısmını şu aralıkla doğrula:",
    "days": " gün",
    "never_check": "Hiçbir zaman",
    "g_engine": "Motor",
    "engine_restic": "restic (şifreleme ve depolama)",
    "engine_rclone": "rclone (Nextcloud ve Google Drive)",
    "not_installed": "yüklü değil",
    "install_hint": "Kurmak için: sudo pacman -S restic rclone",
    "g_about": "Hakkında",
    "about_text": "Maze Backup {v}, Maze Linux'un bir parçasıdır. Şifreleme restic ile yapılır "
                  "(AES-256-CTR, Poly1305-AES doğrulaması, scrypt anahtar türetme).",

    "tray_open": "Maze Backup'ı aç",
    "tray_quit": "Çıkış",
    "tray_still_running": "Maze Backup sistem tepsisinde çalışmaya devam ediyor.",
    "notify_ok_title": "Yedekleme bitti",
    "notify_ok_body": "“{name}” yedeklendi.",
    "notify_fail_title": "Yedekleme başarısız",
    "notify_fail_body": "“{name}”: {reason}",
    "notify_disk_title": "Yedek diski takıldı",
    "notify_disk_body": "“{name}” yedekleniyor…",
    "confirm_delete_title": "Yedek planını sil",
    "confirm_delete": "“{name}” planı silinsin mi?\n\nYedeklenen veriler hedefte kalır ve "
                      "parolasıyla yeniden bağlanılabilir.",
    "confirm_quit_running": "Bir yedekleme çalışıyor. Durdurup çıkılsın mı?",
    "verify_ok": "“{name}” doğrulandı: sorun bulunmadı.",
    "verify_fail": "“{name}” doğrulanamadı: {reason}",
    "verifying": "“{name}” doğrulanıyor…",
    "missing_restic_banner": "Şifreleme motoru (restic) yüklü olmadığı için henüz hiçbir şey "
                             "yedeklenemez. Kurmak için: <b>sudo pacman -S restic rclone</b>.",
    "missing_rclone_banner": "Nextcloud ve Google Drive için rclone gerekir: "
                             "<b>sudo pacman -S rclone</b>.",
    "never": "hiç",
    "just_now": "az önce",
    "min_ago": "{n} dk önce",
    "hour_ago": "{n} saat önce",
    "day_ago": "{n} gün önce",
    "today_at": "bugün {t}",
    "yesterday_at": "dün {t}",
    "tomorrow_at": "yarın {t}",
    "dur_s": "{s} sn",
    "dur_ms": "{m} dk {s} sn",
    "dur_hm": "{h} sa {m} dk",
    # ── yeniden tasarlanan arayüz ──
    "side_backups": "Yedekler",
    "side_restore": "Başka bir yedekten geri yükle",
    "side_running_pct": "Yedekleniyor · %{pct}",
    "welcome_title": "Bu bilgisayarı yedekleyin",
    "welcome_text": "Maze Backup dosyalarınızı, bir yere gitmeden önce bu bilgisayarda şifreler: "
                    "USB disk, rsync.net, Nextcloud, Google Drive ya da kendi sunucunuz. "
                    "Onları yeniden yalnızca sizin parolanız açabilir.",
    "welcome_new": "Yedek kur",
    "welcome_new_d": "Klasörleri ve şifreli kopyanın nereye gideceğini seçin.",
    "welcome_restore": "Mevcut bir yedekten geri yükle",
    "welcome_restore_d": "Daha önce ya da başka bir bilgisayarda alınmış bir yedeğe bağlanıp "
                         "dosyalarınızı geri alın.",
    "wiz_title_attach": "Yedekten geri yükle",
    "att_tgt_head": "Yedek nerede?",
    "att_tgt_sub": "Mevcut Maze Backup yedeğinin bulunduğu yeri seçin. Yedek yalnızca okunur, "
                   "asla değiştirilmez.",
    "att_pw_head": "Şifreleme parolasını girin",
    "att_pw_sub": "Bu yedek oluşturulurken belirlenen parola. Dosyalarınız burada, bu bilgisayarda "
                  "çözülür; sunucu onları hiçbir zaman şifresiz görmez.",
    "keep_in_keyring_restore": "Parolayı sistem anahtarlığında hatırla",
    "attach_connect": "Bağlan",
    "restore_only": "Yalnızca geri yükleme",
    "restore_only_status": "Geri yükleme için bağlı; bu bilgisayardan ona hiçbir şey yazılmaz",
    "confirm_delete_restore": "“{name}” bağlantısı kaldırılsın mı?\n\nYedeğin kendisine dokunulmaz; "
                              "parolasıyla yeniden bağlanabilirsiniz.",
    "tab_versions": "Sürümler",
    "tab_activity": "Etkinlik",
    "tab_settings": "Ayarlar",
    "backed_up_ago": "{when} yedeklendi",
    "st_error_line": "Son yedekleme başarısız: {reason}",
    "sched_daily": "Her gün {t}",
    "sched_weekly": "Her {d} {t}",
    "of_size": "{done} / {total}",
    "today": "Bugün",
    "yesterday": "Dün",
    "this_week": "Bu hafta",
    "col_name": "Ad",
    "col_size": "Boyut",
    "col_modified": "Değiştirilme",
    "rs_files_of": "Dosyalar · {when}",
    "rs_restore_all": "Bu sürümü geri yükle",
    "rs_restore_some": "Seçilen {n} öğeyi geri yükle",
    "rs_selected": "{n} öğe seçildi",
    "rs_what": "{when} tarihli sürümden {what} geri yüklenecek.",
    "rs_what_all": "her şey",
    "rs_what_some": "seçilen öğeler ({n})",
    "rs_orig_hint": "Şu anda var olan dosyaların yerine yedeklenmiş sürümleri konur.",
    "rs_working": "İndiriliyor ve şifresi çözülüyor…",
    "choose": "Seç…",
    "open_folder": "Klasör olarak aç",
    "open_folder_tip": "Yedeği dosya yöneticinizde salt okunur bir klasör olarak açar. Dosyalar "
                       "siz açtıkça bu bilgisayara indirilip burada çözülür.",
    "opening_folder": "Açılıyor…",
    "close_folder": "Klasörü kapat",
    "open_folder_failed": "Yedek klasör olarak açılamadı (FUSE kullanılabilir mi?).",
    "plan_name_title": "Ad",
    "folders_title": "Klasörler",
    "folders_sub": "Bu yedeğin içerdikleri.",
    "keep_title": "Eski sürümler",
    "enc_title": "Şifreleme parolası",
    "enc_sub_settings": "Her şey bu bilgisayardan çıkmadan önce AES-256 ile şifrelenir.",
    "pw_saved": "Parola sistem anahtarlığında saklanıyor; zamanlanmış yedekler kendi kendine çalışır.",
    "pw_not_saved": "Parola saklanmıyor; gerektiğinde sorulur. Zamanlanmış yedekler parola "
                    "olmadan çalışamaz.",
    "verify_sub": "Saklanan verinin bir kısmını geri okur ve doğru çözüldüğünü denetler.",
    "verify_now": "Şimdi doğrula",
    "remove_title": "Kaldır",
    "remove_sub": "Bu yedeği Maze Backup'tan kaldırır. Yedeklenen veriler yerinde kalır ve "
                  "parolasıyla yeniden bağlanabilir.",
    "remove_plan": "Yedeği kaldır",
    "save_changes": "Değişiklikleri kaydet",
    "revert": "Vazgeç",
    "unsaved": "Kaydedilmemiş değişiklikler",
    "limit_hint": "Yavaş bağlantılarda işe yarar; 0 sınırsız demektir.",
    "check_hint": "Her yedeğin küçük bir bölümünü yeniden okuyup doğru çözüldüğünü denetler.",
    "locked_text": "Bu yedek şifreli. Sürümlerini görmek için parolasını girin.",
    "n_versions": "{n} sürüm",
    "stop_and_quit": "Durdur ve çık",
    "folder_title": "Bu yedeğin klasörü",
    "folder_hint": "Her yedek hedefte kendine ait bir klasöre yazılır; böylece yedekler asla "
                   "karışmaz. Alt klasör için / kullanın, ör. MazeBackup/Belgeler.",
    "folder_title_attach": "Yedeğin bulunduğu klasör",
    "folder_hint_attach": "Bu yedek oluşturulurken seçilen klasör, ör. MazeBackup/Belgeler.",
    "folder_ph": "MazeBackup/Belgeler",
    "folder_preview": "Kaydedileceği yer: {where}",
    "need_folder": "Bu yedek için bir klasör adı girin.",
    "bad_folder": "Bu klasör adı kullanılamaz (“..” kullanılamaz).",
    "folder_in_use": "“{name}” yedeği bu klasörü zaten kullanıyor. Başka bir ad seçin.",
    "wiz_exists_here": "Bu klasörde zaten bir yedek var. Başka bir klasör adı seçin; o yedeği "
                       "kullanmak istiyorsanız “Başka bir yedekten geri yükle” ile bağlanın.",
    "filters_title": "Nelerin dışarıda kalacağı",
    "filters_sub": "Filtreler, yukarıdaki klasörlerin içinde neyin atlanacağını belirler.",
    "skip_hidden": "Gizli dosya ve klasörleri atla",
    "skip_hidden_hint": "Adı nokta ile başlayan ve ev klasörünüzün hemen içinde duran öğeler: "
                        "uygulama ayarları, önbellekler, tarayıcı profilleri, oyun verileri. Kendi "
                        "seçtiğiniz klasörler (örneğin .git'iyle bir proje) gizli dosyalarını korur.",
    "keep_anyway": "Bunları yine de yedekle",
    "hk_ssh": "SSH anahtarları",
    "hk_gnupg": "GPG anahtarları",
    "hk_config": "Uygulama ayarları",
    "hk_local": "Uygulama verileri",
    "hk_mozilla": "Firefox profili",
    "hk_thunderbird": "Thunderbird postaları",
    "add_hidden": "Ekle",
    "add_hidden_ph": "Diğer, ör. .password-store",
    "add_hidden_bad": "Nokta ile başlayan bir gizli klasör adı girin, ör. .password-store.",
    "skip_caches_hint": "Tarayıcı ve uygulama önbellekleri, çöp kutusu, node_modules, "
                        "__pycache__, yarım inmiş dosyalar.",
    "max_size": "Şundan büyük dosyaları atla",
    "max_size_none": "Sınır yok",
    "excludes_hint": "Her satıra bir kalıp. Tam yol tek bir klasörü atlar (~/VirtualBox VMs); "
                     "yalnızca ad her yerde atlar (node_modules); * her şeyle eşleşir (*.iso).",
    "preview_btn": "Nelerin yedekleneceğini göster",
    "preview_running": "Sayılıyor…",
    "preview_counting": "Sayılıyor… şu ana kadar {n} dosya",
    "preview_result": "Bu filtrelerle bir yedek {n} dosya ({size}) alır. Hiçbir şey yazılmadı.",
    "preview_missing": "Bulunamadı: {paths}.",
    "latest": "En yeni",
    "ph_backup_short": "Şifreleniyor ve gönderiliyor",
    "step_target_attach": "Yedeğin yeri",
    "step_encrypt_attach": "Parola",
    "pw_saved_restore": "Parola sistem anahtarlığında saklanıyor.",
    "pw_not_saved_restore": "Parola saklanmıyor; bu yedeği açtığınızda sorulur.",
    "locked_files": "Kilitli",
    "unlock": "Parolayı gir",
}
