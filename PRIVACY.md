# Privacy policy

SD Studio stores prompts, images, model metadata, preferences and pairing
information on the devices you use. The Windows backend runs inference
locally. A paired Android client exchanges requests, image data, job status
and settings with the Windows server you authorize. Local discovery can
broadcast on your network. Enable pairing only on trusted networks.

Setup and optional features make network requests:

- Installation downloads the portable runtime from [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement)
  and resolves helper packages from [PyPI](https://policies.python.org/pypi.org/Privacy-Notice/)
  or your configured package index. Selected weights can come from
  [Hugging Face](https://huggingface.co/privacy), GitHub and other listed providers.
- Online search, previews and model downloads can send queries, file IDs,
  request headers and optional access credentials to [Civitai](https://civitai.com/content/privacy),
  hosts you configure and their delivery networks. Providers can see your
  network address. An update source you configure can be checked in the background.
- Local inference does not require sending prompts or generated images to
  a hosted inference API. Third-party software, models, extensions, proxies
  and remote servers are governed by their own policies. Review their settings.

Remove pairings you no longer use. Uninstall can preserve user data. Check
both devices and backups when removing local copies. Public GitHub issues
are public by design. Do not post private images, tokens, pairing codes,
private network details or unredacted logs. Use [security reporting](SECURITY.md)
for sensitive concerns.
