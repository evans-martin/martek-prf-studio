# Martek PRF Studio

A desktop editor for [NetLogger](https://www.netlogger.org) club profile (`.prf`) files, for Windows and Linux.

- Download a profile (HTTPS, FTPS, SFTP, FTP) and upload it back (FTP, FTPS, SFTP, HTTPS), with a diff against the server copy first
- Find and resolve duplicate call signs
- Check every entry against QRZ.com (needs a QRZ XML Data subscription)
- Import Member IDs from any CSV roster; move Preferred Names out of Remarks

Not affiliated with NetLogger or QRZ.com.

## Download

Get the latest version from the [Releases page](../../releases/latest):

| Platform | File |
| --- | --- |
| Windows | `Martek_PRF_Studio_Setup_vX.Y.Z.exe` (installer) or the portable `.zip` |
| Debian, Ubuntu, Mint | `martek-prf-studio_X.Y.Z_amd64.deb` (`sudo apt install ./file.deb`) |
| Other Linux (64-bit) | `martek-prf-studio-X.Y.Z-linux-x86_64.tar.gz` (extract, run `./install.sh`) |

Windows shows "Windows protected your PC" because the installer is not code-signed. Choose **More info**, then **Run anyway**.
Check your download against `SHA256SUMS.txt` on the release page if you like.

The [User Guide](prfstudio/assets/User_Guide.pdf) is also built into the app (`...` menu, or F1).

## Build it yourself

- Windows: `build_installer.bat` (Python 3.10+; installs Inno Setup with winget if needed)
- Linux: `./build_linux.sh`
- Run from source: `pip install -r requirements.txt` then `python run_prfstudio.py`
- Tests: `pip install pytest pyftpdlib pyopenssl` then `python -m pytest`

Releases are built automatically by GitHub Actions; see [RELEASING.md](RELEASING.md).

## License

MIT, see [LICENSE](LICENSE).
