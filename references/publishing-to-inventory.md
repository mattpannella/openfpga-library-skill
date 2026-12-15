# Publishing a core to the openFPGA Library (inventory)

The openFPGA Library (https://github.com/openfpga-library/analogue-pocket, site https://openfpga-library.github.io/analogue-pocket/) is the inventory that updaters such as pupdate and Pocket Sync read. What a core ships becomes the record every updater and user sees, and some of it (platform name, category, image) is **shared with every other core on the same platform**. Read this before tagging a release that will be submitted, and before changing `Platforms/` in a core that is already listed.

Facts below were read from the inventory's own code (`.github/workflows/updater/lib/`, `.github/workflows/new-core-issue.yml`, `.github/ISSUE_TEMPLATE/new-core.yml`) and its data in December 2026. Re-read that code if behaviour seems to differ: the updater is the source of truth, not this file.

## How a core gets in, and why mistakes go unnoticed
1. The author opens a **New Core** issue with the GitHub repo, plus optionally an **Asset Filter** regex (release has several assets) or a **Path** (core zip is a file committed to the repo instead of a release asset).
2. A workflow downloads the zip and runs `openfpga-validator`, but with `continue-on-error: true`: **validation errors do not block the submission**, and the bot only comments when the download itself fails. The repo is then added to `_data/sources.yml`.
3. Every 30 minutes an updater re-reads every source, parses each new release zip and writes `_data/cores/<author>.<shortname>.yml`, `_data/platforms/<id>.yml`, the core icon and the platform image. A parse error is logged in the inventory's Actions run and skipped; **the author is never told**, the release just never appears.

So the author has to catch problems before tagging. Run the same validator locally or in release CI and treat errors as build failures:
```bash
npx openfpga-validator@latest check path/to/Author.Core_1.2.0_2026-12-14.zip
python3 scripts/inventory_check.py path/to/Author.Core_1.2.0_2026-12-14.zip [--roms DIR]
```
`openfpga-validator` checks the zip against Analogue's rules. `inventory_check.py` checks it against the inventory: required types, folder name, platform JSON and image compared with the existing record (decoded the way the inventory renders it), look-alike platform ids and categories, an MRA with `md5`/`crc` beside every instance JSON (with `--roms`, the `md5` is compared with the ROM files you booted), and `updaters.json`. It reads the live inventory API by default or a local clone with `--inventory PATH`. Its CHECK lines need a person's judgement: show them to the human rather than deciding alone.

## Release and zip mechanics
- **Release asset selection.** By default the updater takes, per GitHub release, the first asset whose name matches `\.zip$`. If a release carries more than one zip (debug build, source bundle, Analogizer variant) submit an Asset Filter regex, or the wrong zip may be parsed.
- **Releases are keyed by download URL.** Deleting and re-uploading an asset with the same name is never re-parsed. Fix a bad release by cutting a new version, not by replacing the asset.
- **Releases are scanned newest first and the scan stops at the first release with nothing new.** Don't backfill old releases expecting them to be picked up.
- **Date** comes from the asset's upload time; **version** and `date_release` come from core.json. Bump both for every release; a release whose core.json still says the previous version looks like the old one to updaters and users.
- **Zip layout:** `Cores/` and `Platforms/` at the zip root (also `Assets/` when shipping instance JSONs or MRAs). A top-level wrapper folder means nothing is found. Name the zip `Author.Core_Version_YYYY-MM-DD.zip`.
- **Core folder name must equal `<author>.<shortname>` from core.json exactly**, including case. The updater lists `Cores/*`, then builds the id from core.json and reopens `Cores/<id>/data.json` by that id.
- **Build the zip in CI, from a tag.** A workflow that builds or collects the `.rbf_r`, assembles the folder tree, zips it, runs `openfpga-validator`, and attaches the zip to the GitHub release avoids hand-zipped mistakes (a stale `.rbf_r`: every Quartus rebuild needs a freshly reversed `.rbf_r`, and an old one silently loads the old core, so compare its SHA-256 with the build output; macOS `__MACOSX`/`.DS_Store` junk, wrong root).

## JSON the parser requires (stricter than Analogue's docs in places)
The updater validates with JSON Schema and fails the whole release on a mismatch. Analogue's developer docs (https://www.analogue.co/developer/docs) define what the fields mean; the Pocket also enforces length limits the inventory does not check: core.json `shortname` and `author` at most 31 characters, `description` at most 63, `url` at most 63, `version` at most 31; platform `name`, `manufacturer` and `category` at most 31; the `Cores/` folder name must match `author.shortname`.
- **core.json** `core.metadata`: `platform_ids` (array of strings), `shortname`, `description`, `author`, `url` (must be a valid URI), `version` (string), `date_release` (string, `YYYY-MM-DD`). `core.framework`: `version_required` (**string**, `"1.1"` not `1.1`), `sleep_supported`, `dock.supported`, `dock.analog_output`, `hardware.link_port` (all booleans, all required even when false).
- **data.json** every slot needs `name`, `required`, `parameters`. `parameters` may be an integer or a string; **a string is always read as hex** (`"0x113"` and `"113"` both mean 0x113, so `"16"` is 0x16, not 16).
- **Platforms/<id>.json** `platform.name`, `platform.manufacturer`, `platform.year` (**integer**) required; `category` is optional to the schema but the site groups by it, so always set it. Ship a platform JSON for every id in `platform_ids`. A platform record is written only from a zip that ships it; the site-generation step then looks up the platform for each core's first platform id and reads its category, so an id with no record anywhere probably crashes page generation for the whole inventory (read from the code, not observed).
- **Optional files the inventory reads:** `Cores/<id>/info.txt` (shown as the release description), `Cores/<id>/icon.bin` (36x36), `Platforms/_images/<id>.bin` (521x165), `Cores/<id>/updaters.json`, and the repo's `.github/FUNDING.yml` (sponsor links).

## Platforms: reuse, never fork (shared record)
On each core's **newest** release the updater **overwrites** `_data/platforms/<id>.yml` with that zip's `Platforms/<id>.json` and `assets/images/platforms/<id>.png` with that zip's `Platforms/_images/<id>.bin`. Whatever a core ships for an existing platform id replaces it for every core on that platform. A different platform id with the same meaning creates a second entry and splits users across two platforms.

This has already happened: `playstation` vs `psx` (both "PlayStation"), `mp3player` vs `pocketmp3` (both "MP3 Player"), `mk` vs `mortalkombat`, `cps3` vs `cps3multi`, `segasys1` vs `segasystem1`, `segasysc` vs `system_c`, `term2` vs `terminator2`, `totcarn` vs `totalcarnage`. Don't add to the list, and don't treat it as a list of correct ids.

Before choosing a platform id:
1. Get the current platform list: `https://openfpga-library.github.io/analogue-pocket/api/v3/platforms.json` (id, category, name, manufacturer, year), or `_data/platforms/*.yml` in a local clone.
2. Search it by meaning, not only by exact id: name, manufacturer, year, common abbreviations, regional names (Genesis/Mega Drive, PC Engine/TurboGrafx-16, PlayStation/PSX), and generic names (an "MP3 Player" and a "Music Player" are the same kind of platform). This step takes judgement; when unsure, show the human the candidates and ask instead of inventing a new id.
3. If a match exists, use **its id**, and copy its platform JSON fields **exactly** (name, manufacturer, year, category). If you think the existing record is wrong, raise it with the inventory or that platform's other authors; don't fix it silently from your core's release.
4. **Reuse the existing platform image, byte for byte.** Take `Platforms/_images/<id>.bin` from the latest release zip of a core already listed on that platform (`download_url` in `_data/cores/<core>.yml`, or that core's GitHub releases). Don't draw, regenerate or "improve" it.
5. Only when nothing matches, create a new id (lowercase a-z0-9_, at most 15 characters, not starting with `_`), a new platform JSON and a new image. Arcade boards: check whether the board or system already has an id (`cps2`, `segasys1`...) before making a per-game platform.

When a core has several `platform_ids`, every one of them is a shared record: apply the same checks to each.

## Categories: use one that exists
Category is how the site and updaters group platforms. Categories in use (December 2026, platform count): Arcade 284, Computer 48, Console 35, Arcade Multi 31, Handheld 25, Others 5, Utility 3, Tools 2, Music 2, Media 2, and single-use Music Players, Media Players, Fantasy Console, openfpgaOS. Near-duplicates (Utility/Tools, Music/Music Players, Media/Media Players) are the drift to avoid.
- Pick an existing category; re-check the live list first (platforms.json above, `cut`/`sort | uniq -c` on `category`).
- Prefer the established, more widely used spelling over a single-use variant.
- A new category is a last resort for something with no reasonable home; say why to the human before using it. Creating a new category that only rewords an existing one makes the inventory worse for everyone.
- For an existing platform, the category is part of that platform's record: keep it (see above).

## Arcade cores: ship an MRA for every supported ROM
ROM files for arcade cores are currently built by hand by one volunteer for every hosted core. An updater plugin will parse MRAs and build the ROMs for users automatically, which only works if authors ship them.
- **One MRA per instance JSON, next to it, with the same base name:** `Assets/<platform>/<Author.Core>/Some Game (World).json` and `Assets/<platform>/<Author.Core>/Some Game (World).mra`. Every instance JSON the core ships, including clones, bootlegs and regional sets, gets one.
- The MRA must produce **exactly the file(s) the instance JSON's data slots load**: same byte layout (interleave, padding/fill, patches, ordering). The pairing by base name is how a builder knows which output file an MRA is for, so keep the names identical. If the core loads several files per game, cover all of them and say in the MRA which `<rom>` produces which file.
- **Every `<rom>` that assembles data carries `md5`**: the lowercase hex MD5 of that rom's assembled output, i.e. of the exact file the Pocket loads. Compute it from the file you booted, not from the MAME zip. MiSTer's loader treats a missing `md5` or `md5="none"` as "don't check" (`Main_MiSTer/support/arcade/mra_loader.cpp`); for a Pocket builder that means no way to tell a wrong ROM from a right one, so neither is acceptable here.
- **Every `<part>` read from a zip carries `crc`** (the MAME CRC32 of that file), so a builder can pick the right file and report a bad dump instead of producing a corrupt ROM.
- Required elements: `<misterromdescription>` root, `<name>` (the game title as shown), `<setname>` (MAME set name of this game, clone or parent), `<mameversion>` (the MAME version the set names and CRCs come from), and `<rom index="..." zip="parent.zip" md5="...">`.
- **Use merged MAME sets.** In a merged set every clone's files live in the parent's zip, so `zip` names exactly one file: the parent set's zip, also for clones (a clone of `exerion` uses `zip="exerion.zip"`, with `<setname>` saying which clone it is). Don't list `clone.zip|parent.zip` the way split-set MRAs do: builders then have to guess which set layout the user has. Only a separate BIOS or device set that a merged set doesn't contain (e.g. `neogeo.zip`) may be named, on the `<part zip="...">` that needs it. Because a merged zip can hold same-named files from several clones, the `crc` on each part is what tells a builder which file to take; take the CRCs and names from the `<mameversion>` you name.
- Format as parsed by MiSTer: `<part zip name crc offset length repeat map>`; a `<part>` with hex text and `repeat` is fill data; `<interleave input output>` groups parts with `map` per part; `<patch offset>` writes hex bytes after assembly. Use only these; a builder can't reproduce layout rules that live only in your build scripts.
- Test the MRA by building the ROM from merged MAME sets with an MRA tool, checking its MD5 matches the `md5` attribute, and booting it on the Pocket through the matching instance JSON. An MRA nobody has built from is a guess.
- If the core has DIP switches or other per-game settings in the MRA tradition (`<switches>`/`<dip>`), keep them in the MRA as well even if the core configures them another way.

## updaters.json
Optional file at `Cores/<Author.Core>/updaters.json`, read by the inventory and updaters:
```json
{
  "license": { "filename": "beta.bin" },
  "previous": [ { "shortname": "OldName", "author": "OldAuthor", "platform_id": "oldplatform" } ],
  "declare_ai": [ "Claude" ]
}
```
- `license`: the core needs a user-supplied license/key file; sets `requires_license` in the inventory. (Without it the inventory guesses from a data slot named `COINOPKEY`, `JTBETA` or `License`.)
- `previous`: the core was renamed (author, shortname or platform). Lets updaters migrate users' installs, settings and saves instead of leaving a duplicate.
- `declare_ai`: names of AI tools used to build the core. **If Claude helped build the core, add `"Claude"` to `declare_ai` yourself** when creating or updating the release packaging (create `updaters.json` if missing; keep other tools already listed; don't remove entries). Don't wait to be asked.

## Pre-submission checklist
1. Zip from CI, root contains `Cores/` and `Platforms/` (and `Assets/` if used), named `Author.Core_Version_YYYY-MM-DD.zip`, attached to a new GitHub release; only one `.zip` asset or an Asset Filter ready.
2. `Cores/<author>.<shortname>/` matches core.json exactly; `version` and `date_release` bumped; `.rbf_r` from this build.
3. `npx openfpga-validator@latest check <zip>` and `scripts/inventory_check.py <zip>` report no errors, and every CHECK line has been decided with the human.
4. Required JSON fields present with the right types (string `version_required`, integer `year`, URI `url`, `YYYY-MM-DD` date).
5. Each platform id checked against the live inventory; existing ones reuse id, JSON fields and image `.bin` byte for byte; new ones justified.
6. Category is an existing one.
7. Arcade: an MRA beside every instance JSON, same base name, merged MAME set (`zip` = parent set only), `md5` on every `<rom>` equal to the MD5 of the file the Pocket loads, `crc` on every zip `<part>`, verified by building and booting.
8. `updaters.json`: `declare_ai` includes Claude if Claude helped; `previous` if renamed; `license` if a key file is needed.
9. `info.txt` describes the core and credits upstream authors; `icon.bin` present.
10. After submitting, check the inventory's Actions run or `_data/cores/` within an hour or so to confirm the release was parsed.
