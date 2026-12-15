# openfpga-library-publishing

A [Claude Code](https://claude.com/claude-code) skill for releasing Analogue Pocket openFPGA cores and submitting them to the [openFPGA Library](https://github.com/openfpga-library/analogue-pocket) inventory: release zip and CI, what the inventory's parser requires, reusing existing platform ids, images and categories, MRAs for arcade cores, and `updaters.json`.

## Install
```bash
git clone https://github.com/openfpga-library/openfpga-library-skill ~/.claude/skills/openfpga-library-publishing
```
Claude Code loads it automatically when you package or submit a core, or run `/openfpga-library-publishing`. Claude.ai: zip the folder and upload it under Settings > Skills.

## Layout
- `SKILL.md`: the rules that matter most and the workflow
- `references/publishing-to-inventory.md`: every rule with the reason for it, and a pre-submission checklist
- `scripts/inventory_check.py`: checks a release zip against the live inventory (Python 3, standard library only)

## Checker
```bash
python3 scripts/inventory_check.py Author.Core_1.2.0_2026-12-14.zip
python3 scripts/inventory_check.py Author.Core_1.2.0_2026-12-14.zip --roms path/to/booted/roms   # verify MRA md5 values
python3 scripts/inventory_check.py Author.Core_1.2.0_2026-12-14.zip --inventory ../analogue-pocket   # local clone instead of the API
```
It reports ERROR (rejected, or would overwrite a shared platform record), WARN, CHECK (look-alike platform or category: decide by hand) and OK, and exits 1 on any ERROR. Run [openfpga-validator](https://github.com/neil-morrison44/openfpga-validator) as well; it checks the zip against Analogue's own rules.

Works without Claude too: core authors can run the checker in release CI.

## Related
[analogue-pocket-dev-skill](https://github.com/alfatreze/analogue-pocket-dev-skill) covers core development itself (APF, JSON definitions, bridge, timing).

## License
[MIT](LICENSE)
