What ICEHOUSE needs to fit a mod package for the US edition to another one (`icehouse/edition.py`). Sizes, checksums and names, no game data.

- `<title>.json`: every `.cas` and `.toc` of that edition with update 1.60, as `{"game\\Data\\...": [size, SHA-256]}`. Without it the edition is refused.
- `<mod name> <version>.xz`: what goes where for one package, made by `packaging/edition_table.py`.
