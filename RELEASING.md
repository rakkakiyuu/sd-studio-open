# Releasing SD Studio

Use the [public workflow](https://github.com/rakkakiyuu/sd-studio-open/actions/workflows/studio.yml).
The private development mirror does not run builds. Existing releases are never
overwritten. The source must be a reviewed commit on public main.

## Verify

1. Update release-identity.json, client/client_version.py, Android version constants,
   client/dist/android/latest.json, installer versions and catalog, notices, changelog,
   issue template and guides. Increment the Android version code. Review all new
   dependencies, licenses and asset provenance. Review [Code signing policy](CODE_SIGNING.md).
2. Push the reviewed version change. Pull requests and pushes to main run Windows
   tests and build both clients. The workflow uses a disposable Android key for
   test packaging. Its only normal build artifact is the **unsigned** aligned APK.
3. Review the run and download its unsigned-android artifact within seven days.
   Check the exact SHA and the changes since the last release. Never sign a fork
   or pull-request artifact. Do not reuse a working-tree APK: local line endings
   and tool versions can differ. Test ZIPs and private keys must never be uploaded.

## Sign locally and stage

On a trusted machine with Android SDK Build Tools 34.0.0 and GitHub CLI, set
the variables below for the **new** version. Use the release keystore locally.
Let apksigner prompt for its password. Do not paste the password into a command.

```powershell
$repo = 'rakkakiyuu/sd-studio-open'
$run = Read-Host 'Successful public main push run ID'
$info = gh run view $run -R $repo --json headSha,headBranch,conclusion,event | ConvertFrom-Json
$sha = git rev-parse HEAD
if ($info.event -ne 'push' -or $info.headSha -ne $sha -or $info.headBranch -ne 'main' -or $info.conclusion -ne 'success') { throw 'Wrong build' }
$id = Get-Content release-identity.json | ConvertFrom-Json
$tag = "v$($id.public_version)"
$apk = "sd-shell-$($id.android_version_code).apk"
$work = New-Item -ItemType Directory (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
gh run download $run -R $repo -n unsigned-android -D $work.FullName
if ($LASTEXITCODE) { throw 'Artifact unavailable' }
$signer = "$env:ANDROID_HOME/build-tools/34.0.0/apksigner.bat"
& $signer sign --ks $env:SD_STUDIO_KEYSTORE --out "$work/$apk" "$work/unsigned-$apk"
if ($LASTEXITCODE) { throw 'Signing failed' }
& $signer verify --print-certs "$work/$apk"
if ($LASTEXITCODE) { throw 'Verification failed' }
```

Check the printed fingerprint against the policy before uploading. Ensure the tag
is unused and no release draft exists for it. The only initial attachment must
be the signed APK. The draft target must be the **full commit SHA**.

```powershell
$policy = '[Code signing policy](https://github.com/rakkakiyuu/sd-studio-open/blob/main/CODE_SIGNING.md)'
gh release create $tag "$work/$apk" -R $repo --draft --target $sha --title "SD Studio $($id.public_version)" --notes "Windows Setup is unsigned. $policy"
if ($LASTEXITCODE) { throw 'Draft creation failed' }
$draft = gh api "repos/$repo/releases" --jq ".[] | select(.draft and .tag_name == `"$tag`") | .id"
if ($draft -notmatch '^[0-9]+$') { throw 'Check draft ID' }
gh workflow run studio.yml -R $repo --ref main -f "draft_id=$draft"
```

Only the isolated fetch and stage jobs have write permission, required for draft access. Neither checks out source. The Windows build retains read access.

The manual run checks the release certificate and compares every APK payload
entry against a fresh build. It verifies Setup, guides and ZIP contents. A
separate job without source checkout can add the ZIP to the draft. No workflow
publishes a release. A mismatch is a stop condition, not a reason to relax a check.

## Manual approval

- Check the run summary, source SHA, ZIP hash and release notes. Include a
  **Code signing policy** link, unsigned Windows status, installation steps,
  upgrade notes, privacy link and checksum. Remove the standalone input APK
  from the draft only after confirming the ZIP contains that exact file.
- Test clean install, upgrade, user data retention, removal, a real inference
  and Android upgrade with the exact ZIP. Confirm licensing for changed inputs.
- Approve publication manually. Verify the tag resolves to the reviewed SHA,
  then download the public ZIP anonymously and compare its SHA-256. Mirror
  only the verified artifact to any private release.
- For a failed draft, inspect logs and attachments before retrying. Never replace
  a published binary in place. Issue a fresh version for a correction.

## Before requesting Windows signing

Confirm MFA and maintainer access, upstream license compatibility (including
the public-domain SDK binary), provenance of tag data and visual assets, and sufficient
independent adoption. Agree with the provider on how to handle the signed
Android input and nested executables. Configure product name and version rules,
test actual Authenticode validation and installation, and require manual approval.
After acceptance, add the provider's required attribution to the signing policy
and release pages. The structural footer test alone cannot verify a signature.
