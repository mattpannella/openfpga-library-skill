---
name: openfpga-library-publishing
description: "Releasing an Analogue Pocket openFPGA core and submitting it to the openFPGA Library inventory (openfpga-library/analogue-pocket), which pupdate and other updaters read. Use when packaging a core release zip, setting up release CI, writing or changing a platform JSON, platform images or categories, choosing a platform id, adding instance JSONs or MRAs for an arcade core, writing updaters.json (declare_ai, previous, license), opening a New Core issue, or finding out why a release did not appear in the inventory. Includes a checker script for release zips."
---

# Publishing a core to the openFPGA Library

The openFPGA Library inventory (https://github.com/openfpga-library/analogue-pocket) parses every listed core's GitHub releases every 30 minutes and is what updaters show users. Parts of what a core ships are **shared with every other core on the same platform**, and the inventory overwrites them from whichever core released last. Its parser also skips a broken release without telling the author. So the work is done before the tag, not after.

Full rules, with the reason for each: `references/publishing-to-inventory.md`. Read it before packaging a release, before touching `Platforms/`, and before adding instance JSONs to an arcade core.

## Rules that matter most
1. **Reuse an existing platform id.** Search the live inventory (`https://openfpga-library.github.io/analogue-pocket/api/v3/platforms.json`) by meaning, not just spelling: regional names, abbreviations, generic names (PlayStation/PSX, MP3 Player/Music Player). When it is unclear, show the human the candidates and ask. Never add another duplicate; there are already eight pairs.
2. **For an existing platform, copy its JSON fields and its `Platforms/_images/<id>.bin` byte for byte** from a core already listed on it. Don't make a new image or "fix" the record from your release; it would overwrite it for everyone.
3. **Use an existing category.** Creating one that rewords an existing category (Tools vs Utility, Music Players vs Music) is rude to the inventory and its users; a new one is a last resort, justified to the human first.
4. **Arcade cores: an MRA beside every instance JSON, same base name**, referencing **merged MAME sets** (`zip` names only the parent set), with `md5` on every `<rom>` equal to the MD5 of the file the Pocket loads, and `crc` on every zip part. These let updaters build ROMs for users automatically instead of one volunteer doing it by hand.
5. **If AI tools helped build the core, add them to `declare_ai` in `Cores/<Author.Core>/updaters.json` without being asked** (e.g. `"declare_ai": ["Claude"]`; create the file if needed, keep existing entries).
6. **Release from CI:** one `Author.Core_Version_YYYY-MM-DD.zip` per GitHub release with `Cores/` and `Platforms/` at its root, `Cores/<author>.<shortname>` matching core.json exactly, a fresh `.rbf_r`, `version` and `date_release` bumped. Never replace an asset in place; cut a new version.
7. **Check before tagging:**
   ```bash
   npx openfpga-validator@latest check Author.Core_1.2.0_2026-12-14.zip
   python3 scripts/inventory_check.py Author.Core_1.2.0_2026-12-14.zip [--roms DIR] [--inventory PATH]
   ```
   Fix every ERROR. Show every CHECK line (look-alike platform or category) to the human and decide together. `--roms DIR` compares MRA `md5` values with the ROM files that were booted; `--inventory` uses a local clone instead of the live API.

## Submitting
Open a New Core issue on openfpga-library/analogue-pocket with the repository, plus an Asset Filter regex if a release has more than one zip, or a Path if the zip is a file in the repo rather than a release asset. The submission's validation does not block it, so a clean local check matters. Within about an hour, confirm `_data/cores/<author>.<shortname>.yml` appeared or updated; if not, the inventory's "Update openFPGA Library" Actions log names the error.

## Keeping this skill accurate
The rules come from the inventory's updater (`.github/workflows/updater/lib/`) and submission workflow, and the MRA rules from MiSTer's `support/arcade/mra_loader.cpp`. When the updater changes, re-read it and update the reference, the checker and the date at the top of the reference. The checker's `ALIASES` list holds look-alike platform names that share no letters; add new pairs when they turn up.
