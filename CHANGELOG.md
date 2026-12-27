# Changelog

All notable changes to this project are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [SemVer](https://semver.org/).

## [1.2.1] - 2026-12-27

### Fixed

- A build saved by Path of Building was not read: the gear and the gems came out empty, so verdicts lost "Instead of",
  "you already have it" and the attribute warnings, and the assistant knew nothing about your gear. This happened with
  a loaded character, and since 1.0.0 after "I equipped it".
- Loading your character lost the quest rewards, so Life, resistances, Spirit and damage came out lower than in game.
  This needs Path of Building 0.27 or newer; with an older one the coach asks you to update it.
- A character loaded with 1.2.0 is loaded again once, and the card says so. It replaces what was loaded, including gear
  marked as equipped since. A build code loaded from 1.2.1 on is never replaced this way.
- A loaded character is refused, and the previous build stays, when most of its gear or skills, or its main skill, could
  not be read. When only a few things are missing, the card names them.
- With Path of Building 0.28 the weapon's basic attack could be taken for your main skill.
- The same download that cannot be loaded is reported once, not at every start.

## [1.2.0] - 2026-12-25

### Added

- Loading your character with one click in Path of Building 2: **Update** opens it (or brings it forward), and when
  you import there (**Items and Skills**) the coach loads the character by itself.
- **Use a build code**: the coach opens the page that gives the code and takes it as soon as you copy it.
- A warning on passives, "What next?" and the assistant while the loaded character is behind your level.
- The assistant can search the web and read pages on poe2db.tw, poe2wiki.net and maxroll.gg (Claude only).
  `web_search` in `settings.json` turns it off.
- MIT License and a guide for contributors.

### Changed

- The passive cards show every node on the way, the notable's own text, what changes (evasion, energy shield, life,
  damage and so on), which conditions the numbers count on and names that are easy to confuse.
- "Toughness" is now called estimated total defence: it is Path of Building's estimate, not text of the game.
- The assistant only answers about Path of Exile 2, keeps to what you asked, and knows which passives you already have
  and what the nearby ones say.

### Fixed

- Passive suggestions could stay old when you moved points without changing how many you had.
- A line break or a quote in the instructions could break the call to an assistant installed as a `.cmd` file.

## [1.1.0] - 2026-12-24

### Added

- The program is now available in English and Spanish, with a selector in the window (**EN** / **ES**).
  It changes at once and is remembered (`language` in `settings.json`).
- README in English, with a Spanish version.

### Changed

- English is now the default language, also after updating from 1.0.0.
- The assistant answers in the chosen language.

## [1.0.0] - 2026-12-24

First version with an installer.

### Added

- Windows installer that needs no administrator rights, Python or Git.
- Choice of assistant (`assistant` in `settings.json`): `auto`, `claude`, `codex` or `off`.
  Answers say which assistant gave them.
- The game log and the character are detected on first start.
- Configurable league (`league`).
- `--self-test <build.xml>` to check an installation without opening any window.
- Automated tests, and installers built with GitHub Actions.

### Changed

- Data is now stored in `%APPDATA%\CoachPoE2` (settings, character, notes and log).
- **Price** builds its search from the mod list that comes with Path of Building 2, so a separate catalogue is no
  longer needed.
- The calculation engine from Path of Assistant is included.
- Copying an item works even if the game log was not found.

### Fixed

- **Price** works with staves.
- An incomplete or damaged build code no longer replaces your character.
- Deaths are counted per zone in the campaign too.
- If `settings.json` cannot be read, the assistant stays off and the file is left untouched.
- Closing the coach, or a crash, also closes the processes it started.
