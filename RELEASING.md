# Making a release

1. Change the version in `prfstudio/version.py`, and update `CHANGELOG.md` (add a `## x.y.z` section).
   Also search for the old version number (`build_*.bat`, `build_linux.sh`, `installer/PRFStudio.iss`, the file headers).
2. Commit and push to `main`. The **tests** workflow must be green.
3. Tag and push: `git tag vX.Y.Z` then `git push origin vX.Y.Z`.
4. The **release** workflow builds the Windows installer + portable zip and the Linux `.deb` + `.tar.gz`, self-tests them,
   and publishes a GitHub Release with the user guide and a `SHA256SUMS.txt`. The release notes come from `CHANGELOG.md`.
   (To build without publishing, run the workflow by hand from the Actions tab and download the artifacts.)
5. Update `docs/User_Guide.pdf` when the guide changes (export it from the doc, replace the file, commit).

The Windows installer is not code-signed, so SmartScreen shows "unknown publisher" (More info > Run anyway).
