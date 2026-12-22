# Contributing to SD Studio

Use English for public documentation, issue titles and new code comments. Keep existing translations and include UI text in English, Japanese and Simplified Chinese when changing user-facing strings.

1. Search [existing issues](https://github.com/rakkakiyuu/sd-studio-open/issues). Report one reproducible problem per issue. Include platform, versions and minimal steps.
2. Fork the repository, create a focused branch and add a regression test. Use a disposable profile. Do not commit generated images, credentials, local settings, signing materials or model weights.
3. From the repository root, run the following checks with Python 3.11+ and Node.js 20+ on Windows.

```powershell
python -B tests/test_business.py
python -B tests/test_gallery_page.py
python -B installer/pack/test_release.py
& ./tests/test_shortcut.ps1 -Work $env:TEMP
$classes = New-Item -ItemType Directory (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
javac --release 8 -d $classes.FullName android/app/src/com/sdstudio/mobile/ViewerSequence.java tests/ViewerSequenceTest.java
java -cp $classes.FullName com.sdstudio.mobile.ViewerSequenceTest
# Requires Chrome and a writable scratch folder for the isolated test profiles.
python -B tests/test_library_ui.py --work $env:TEMP
# Open tests/model_market.html offline in Chrome. The tab title must start with PASS.
Get-ChildItem client/web/*.js | ForEach-Object { node --check $_.FullName }
```

See [README](README.md) for packaging. The Android build requires a keystore. A development signature cannot update an official installation. Never share keys or passwords.

Open a pull request against main and explain the change, checks run and untested paths. Contributions must be yours to license under GPL-3.0-only. Report security issues [privately](SECURITY.md).
