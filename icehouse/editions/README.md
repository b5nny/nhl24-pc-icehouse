What ICEHOUSE needs to fit a mod package for the US edition to another one (`icehouse/edition.py`). The files are added when a launcher is
built and are not in git; without them the other edition is refused.

- `<title>.json`: every `.cas` and `.toc` of that edition with update 1.60, as `{"game\\Data\\...": [size, SHA-256]}`.
- `<mod name> <version>.xz`: what goes where for one package: names, sizes and checksums, no game data.
- `<mod name> <version> <title>.xz`: pieces that the package only describes by where they are in the US game, for what is not the same in both
  editions. This one holds data.

`packaging/edition_table.py` makes the last two.
