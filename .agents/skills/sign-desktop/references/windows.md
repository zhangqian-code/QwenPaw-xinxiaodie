# Windows Authenticode signing

## Current repository state

- `scripts/pack-tauri/build_win_pyinstaller.ps1` creates an NSIS installer but
  the repository has no configured `certificateThumbprint`, `timestampUrl`, or
  signing provider command.
- The bundle embeds PyInstaller, Python, Node, channel runtime, `.exe`, `.dll`,
  and `.pyd` files. Signing only the outer NSIS installer leaves executable
  payloads unidentified; sign supported native payloads before Tauri bundles
  them, then sign the Tauri executable and installer.
- The Windows path must be exercised on Windows or a Windows CI runner before
  it is called release-ready.

## Choose the trust provider

Use a publicly trusted Code Signing product, not an SSL/TLS certificate. The
private key may be exposed through the Windows certificate store by a hardware
token/KSP, or through a managed signing service and custom command. Select the
provider based on the publisher's jurisdiction and CI requirements; do not
assume Azure Artifact Signing Public Trust is available in every country.

For a certificate available in `Cert:\CurrentUser\My`, configure Tauri under
`bundle.windows` with the public thumbprint, `digestAlgorithm: "sha256"`, and
the certificate provider's RFC 3161 `timestampUrl`. For cloud/HSM signing, use
Tauri's `signCommand` with `%1` as the target and keep authentication in the
provider's protected environment variables or workload identity.

## Sign and verify

1. After staging `console/src-tauri/binaries`, sign supported PE payloads
   (`.exe`, `.dll`, `.pyd`) with SHA-256 and an RFC 3161 SHA-256 timestamp.
   Treat SignTool warnings as release failures unless explicitly reviewed.
2. Run the normal Tauri Windows build so its configured signer covers the main
   executable and NSIS artifacts.
3. Verify representative nested payloads and the final installer:

```powershell
Get-AuthenticodeSignature $installer.FullName |
  Format-List Status, StatusMessage, SignerCertificate
signtool verify /pa /all /v $installer.FullName
```

Require `Status: Valid`, a trusted timestamp, and the intended publisher. Then
install and launch on clean supported Windows 10 and Windows 11 systems,
including one system with Smart App Control/SmartScreen enabled. A new valid
certificate can still need reputation; signature validity and SmartScreen
reputation are separate observations.

Authoritative references:

- <https://learn.microsoft.com/windows/win32/seccrypto/using-signtool-to-sign-a-file>
- <https://v2.tauri.app/distribute/sign/windows/>
- <https://learn.microsoft.com/azure/artifact-signing/quickstart>
