# Code signing policy

## Current status

The public source of record is [sd-studio-open](https://github.com/rakkakiyuu/sd-studio-open).
Windows Setup is currently unsigned. No code signing service or foundation has
approved this project. A SHA-256 checksum detects file changes when compared
with an independently obtained digest. It does not identify a Windows publisher.

Android releases use the same offline-controlled signing key for updates. The
release certificate SHA-256 fingerprint is
`682f4358926af246997158c389e394017ec4de9afa420c560d958cc759e3a6bd`.
The key and its password must stay off GitHub, including Actions secrets.
Never install a CI test build over a production installation.

## Roles and approval

- Committer and reviewer of external contributions — [@rakkakiyuu](https://github.com/rakkakiyuu).
- Signing and publication approver — [@rakkakiyuu](https://github.com/rakkakiyuu).

This project currently has one designated maintainer. All maintainers must
use MFA for source control and any signing service. External changes require
maintainer review. Review the exact source revision, build and packaging
scripts, permissions, dependencies, artifact digest and checks before each
manual signing decision. Decline mismatched revisions or unsigned inputs
where an established signature is required.

The [release procedure](RELEASING.md) separates verification from staging.
Branches and pull requests cannot initiate an automatic publication.
No workflow requests a Windows signature. If signing is introduced, only
project-built binaries may be submitted. Do not sign upstream tools, model
weights, externally supplied installers or arbitrary local files.

Report suspicious artifacts through [SECURITY.md](SECURITY.md). Suspend
distribution while investigating confirmed compromise, revoke affected
access and notify the signing provider when applicable.

See the [privacy policy](PRIVACY.md) and [third-party inventory](Licenses/THIRD-PARTY.md).
