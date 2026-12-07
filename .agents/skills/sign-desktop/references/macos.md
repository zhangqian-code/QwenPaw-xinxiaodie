# macOS Developer ID and notarization

## Current repository state

- `scripts/pack-tauri/build_macos_pyinstaller.sh` falls back to
  `APPLE_SIGNING_IDENTITY=-`, which is ad-hoc signing suitable for local use,
  not public distribution.
- `scripts/pack-tauri/sign_macos_bundle.sh` recursively signs the PyInstaller
  native payload and final `.app`, but its current non-ad-hoc path does not add
  `--options runtime`. Apple notarization requires Hardened Runtime; add it and
  a secure timestamp before treating notarization as wired.
- The build creates a ZIP containing the `.app`. It does not create a PKG, so
  the required certificate is `Developer ID Application`, not `Developer ID
  Installer`.
- `bundle.macOS.minimumSystemVersion` is `14.0`; a native Apple Silicon build is
  not an Intel or universal build.

## Configure

1. Confirm a paid Apple Developer team and a valid `Developer ID Application`
   identity with `security find-identity -v -p codesigning`.
2. For local builds, set `APPLE_SIGNING_IDENTITY` to the full keychain identity.
   For CI, import an encrypted/base64 `.p12` into a temporary keychain, grant
   `codesign` access, and export the resolved identity. Remove the keychain and
   certificate file in an `always` cleanup step.
3. Use App Store Connect API credentials for automation when available:
   `APPLE_API_ISSUER`, `APPLE_API_KEY`, and a temporary
   `APPLE_API_KEY_PATH`. Apple ID notarization instead uses `APPLE_ID`, an
   app-specific `APPLE_PASSWORD`, and `APPLE_TEAM_ID`.
4. Update the signing helper so a real identity uses Hardened Runtime and a
   secure timestamp. Keep `--timestamp=none` only for the ad-hoc `-` identity.
5. Sign nested Mach-O files and frameworks inside-out, then sign the final app.
   Avoid using `--deep` as a substitute for ordered signing; use it only as an
   additional verification check.

## Notarize and staple

After final signing, create the submission ZIP and run `xcrun notarytool submit
<zip> --wait` with a keychain profile or API credentials. Require `Accepted`;
on failure, retrieve the submission log and fix the reported code object.

Staple the accepted ticket to the `.app`, validate it, and recreate the ZIP
because stapling changes the app bundle:

```bash
xcrun stapler staple "dist/tauri-macos/新小蝶.app"
xcrun stapler validate "dist/tauri-macos/新小蝶.app"
spctl --assess --type execute --verbose=4 "dist/tauri-macos/新小蝶.app"
```

Also require:

```bash
codesign --verify --deep --strict --verbose=2 "dist/tauri-macos/新小蝶.app"
codesign -dv --verbose=4 "dist/tauri-macos/新小蝶.app" 2>&1
```

The final assessment must identify a notarized Developer ID source, not an
ad-hoc signature. Test once after transfer through a quarantining channel on a
clean supported Mac.

Authoritative references:

- <https://developer.apple.com/help/account/certificates/create-developer-id-certificates>
- <https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution/>
- <https://v2.tauri.app/distribute/sign/macos/>
