# Changelog

## 1.5.2
- Fixed: "certificate has expired" on QRZ lookups, downloads and uploads on some Windows PCs, although the server's certificate was valid. An expired certificate left behind in Windows was used in place of the current one. Expired Windows certificates are now ignored, and the app also brings Mozilla's list of trusted roots (certifi). Certificates and host names are still always checked.
- When QRZ's certificate cannot be verified, the message says so plainly and says that the password was not sent.

## 1.5.1
- About box now shows the author (name, call sign and email), copyright and license, and a link to the project's GitHub page.
- User guide brought in line with the 1.5.0 app: editing happens in the table (the right-hand panel is the QRZ comparison), Apply QRZ updates picks categories rather than single changes, where backups go, how passwords behave when not remembered, the Needs attention checks, search, the portable zip and all-users install on the Releases page, and the known-hosts file name.

## 1.5.0
- Linux version (64-bit): a .deb for Debian, Ubuntu and Mint, and a .tar.gz with a per-user install.sh for other distributions. Built with build_linux.sh. Same features as Windows; "Remember password" uses the desktop's password store (GNOME Keyring or KWallet).
- `--selftest file.prf` option checks that a packaged build has all of its parts (used to test the Linux packages).
- The user guide (PDF) now covers Linux.

## 1.4.2
- User guide: a PDF (User_Guide.pdf) is bundled. Open it from the ... menu or with F1. The installer places it in the program folder and adds a "User Guide" Start Menu shortcut.

## 1.4.1
- Branding: the Martek PRF Studio logo is now the application icon (window, taskbar, .exe, installer, uninstaller), is shown in the About box, and appears in the installer wizard. The logo is stored in prfstudio/assets/.

## 1.4.0
- Secure transfers. Upload protocols: FTP, FTPS (explicit TLS), FTPS (implicit TLS, port 990), SFTP (SSH, password or private key file) and HTTPS (PUT or multipart POST; no login, user/password or bearer token). Download now also accepts sftp:// and sends a login over https:// only (never plain http://).
- TLS certificates are always verified; an untrusted certificate is refused with a clear message.
- SFTP host keys: the first connection shows the server fingerprint for you to approve (kept in the app's known-hosts file). A key that later CHANGES is refused and nothing is sent.
- Settings: Upload tab has a Protocol selector that shows only the fields that protocol needs, sets the usual port, warns about plain FTP, and has a Test connection button for every protocol. Old "use FTPS" settings are migrated automatically.
- Uploads over HTTPS-less addresses are refused. FTP/FTPS/SFTP uploads are still written to a temporary name, size-checked, then renamed.
- Windows installer (Inno Setup): per-user or all-users install, Start Menu entry, optional desktop icon, optional .prf association, clean uninstall. Run build_installer.bat on Windows. New app icon file.
- Needs the "paramiko" package (added to requirements.txt).

## 1.3.0
- Member ID import: optional third mapping, "Also-known-as column". Call signs listed there (separated by commas, semicolons or spaces) are used to match profile entries that have no direct match - e.g. a member filed under an old call sign. A direct call sign match always wins over an alternate. Guessed automatically from headers like "Also Known As" / "AKA", and remembered with the other mapping. Rows matched this way show "(via <call>)" in the preview.

## 1.2.0
- New: "Import Member IDs from CSV" (... menu or Ctrl+I). Generic - works with any roster export. Pick the CSV, map the Call sign column and the Member ID column (guessed automatically, remembered per file layout), review the preview, import the ticked rows.
- Matches on call sign (case-insensitive). Fills blank Member IDs; IDs that already match are left alone; IDs that differ are only replaced if you tick that option.
- Call signs that appear more than once in the CSV with different numbers are shown as a conflict - you tick which number to use.
- Only digits are imported (NetLogger Member IDs are numbers only); optional "take the number out of values like ABC123". Non-numeric values are skipped and counted.
- Handles quoted commas and multi-line cells in the CSV.

## 1.1.0
- New: "Move Preferred Names out of Remarks". Text typed into Remarks (after the #member id#) is moved to the Preferred Name column and removed from Remarks. Offered automatically after every download, and available from the ... menu. Preview with per-row tick boxes; single-word names are pre-ticked, multi-word text is left for you to review. Remarks equal to the existing Preferred Name are just cleared. "(no club info)" placeholders and entries whose Preferred Name differs from Remarks are never touched.

## 1.0.0
- First release of Martek PRF Studio.
- Open/save NetLogger .prf files (ProfileVersion 2); byte-exact preservation of unedited lines, CRLF and encoding.
- Download via HTTP(S)/FTP/FTPS; upload via FTP/FTPS (atomic .part + rename, size verified), with a diff against the server copy before upload.
- Duplicate call-sign detection (call sign is the key): exact copies auto-removed; differing records go to a resolver where you pick the one to keep and can pull individual fields from the others.
- QRZ.com XML check of every entry: flags differences, not-found and expired licenses, offers one-click or bulk apply.
- Editable table with filters, search, undo/redo, validation, CSV export, local backups, dark/light themes.
