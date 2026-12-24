# Changelog

All notable changes to this project are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Added

- MIT License and a guide for contributors.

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
