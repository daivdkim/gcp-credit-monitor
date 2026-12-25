# Contributing

Thank you for your interest in contributing to **GCP Credit Monitor**!

## Development Setup

```powershell
git clone https://github.com/daivdkim/gcp-credit-monitor.git
cd gcp-credit-monitor
pip install -r requirements.txt
```

## Making Changes

1. Fork the repository and create a feature branch (`git checkout -b feat/my-change`).
2. Keep changes focused and preserve free-tier safety guards (BigQuery refresh `>= 5 min`, Monitoring refresh `>= 60 s`, `maximumBytesBilled` cap).
3. Never commit secrets, service account JSON keys, or personal `config.json` files.
4. Run the checks before opening a pull request:

```powershell
python -m py_compile config.py csv_watcher.py gcp_client.py icons.py startup.py taskbar_band.py tray.py version.py widget.py tests\test_gcp_client.py
python -m unittest discover -s tests -v
python widget.py --smoke-test
```

5. Add a short entry under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.

## Versioning

This project follows [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`). See [CHANGELOG.md](CHANGELOG.md) for the release workflow.
