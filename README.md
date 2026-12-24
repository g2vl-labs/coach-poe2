![Coach PoE2: copy an item in Path of Exile 2 and see at once if it suits your character](assets/banner.png)

# Coach PoE2

**English** · [Español](README.es.md)

[![Latest version](https://img.shields.io/github/v/release/g2vl-labs/coach-poe2?label=version)](https://github.com/g2vl-labs/coach-poe2/releases/latest)
[![Tests](https://github.com/g2vl-labs/coach-poe2/actions/workflows/ci.yml/badge.svg)](https://github.com/g2vl-labs/coach-poe2/actions/workflows/ci.yml)

Coach PoE2 is a small window that sits on top of Path of Exile 2. Copy an item with **Ctrl+C** and it tells you whether to equip it, compared with your own character. Path of Building 2 does the calculations on your PC.

**[Download for Windows](https://github.com/g2vl-labs/coach-poe2/releases/latest)** · [Changelog](CHANGELOG.md) · [Report a problem](https://github.com/g2vl-labs/coach-poe2/issues)

![A ring compared with the one equipped, and the card shown on level up](docs/coach.png)

## What it does

| When | The coach shows you |
|---|---|
| You copy an item with Ctrl+C | **Equip it**, **It depends** or **Don't equip it**, and how your damage, toughness, life and resistances change |
| You level up | The best nearby passive for damage and the best one for defence |
| You click **Price** | The official trade site in your browser, filtered for similar items |
| You ask a question | An answer from the assistant, which sees your gear, gems, passives and notes |
| You die twice in the same zone | A tip from the assistant on what to change |

It also works with the price key of Exiled Exchange 2: you see prices in its panel and the coach's advice next to it.

## Installation

You need Windows 10 or 11, [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases) installed, and the game in English and in windowed fullscreen.

1. Download `CoachPoE2-Setup-<version>.exe` from the [latest release](https://github.com/g2vl-labs/coach-poe2/releases/latest).
2. Open it and follow the steps. It does not ask for administrator rights.
3. Open **Coach PoE2** from the Start menu.

The installer is not digitally signed, so Windows may warn about an unknown publisher. Each release includes a `.sha256` file to check the download with `Get-FileHash`, and is built on GitHub from this code.

To update, install the new version over the old one. Your character and settings are kept.

## First steps

**Load your character.** Export the code from Path of Building 2, or import your character at [solvedexile](https://app.solvedexile.com/poe2) and click **Builds → Copy build code**. Then click **Update** in the coach.

Do it again when you change passives or gems. If you only changed one piece of gear, copy it and click **I equipped it**.

**Put it where you like.** Hold **Alt** and drag it from anywhere. The **✕** sends it to the icon next to the clock; to close it, right-click the icon and choose **Quit**. It hides by itself when you leave the game.

**Choose your language.** Click **EN** or **ES** at the bottom right of the window to switch between English and Spanish. The coach remembers it.

**Tell it how you play.** Write your playstyle in `notes.md`, along with anything you don't want recommended. The assistant reads it every time.

## The assistant

It is optional. If one of these programs is installed and signed in, the coach finds it and uses it with your own subscription:

| Assistant | Program |
|---|---|
| Claude | [Claude Code](https://code.claude.com/docs) |
| Codex (experimental) | [Codex CLI](https://developers.openai.com/codex/cli) |

Codex has not been tested with an active account yet. If you use it, [tell us how it went](https://github.com/g2vl-labs/coach-poe2/issues).

If you have both, you can choose one in the settings. The coach never uses API keys or asks for passwords, and each question counts towards your plan's limits. Without an assistant, item comparisons, passives and the trade search still work.

## Settings and privacy

Everything is stored in `%APPDATA%\CoachPoE2`:

| File | Contents |
|---|---|
| `settings.json` | Language (`en` or `es`), assistant (`auto`, `claude`, `codex` or `off`), league, character and paths |
| `notes.md` | Your notes about how you play |
| `build/actual.xml` | Your character |
| `coach.log` | A log to check if something fails |

The coach has no server and collects no data. When the assistant is used, your character, your notes and the copied item are sent to its provider (Anthropic or OpenAI). With `"assistant": "off"` nothing is sent.

## Path of Exile 2 rules

The coach follows [GGG's policy for third-party tools](https://www.pathofexile.com/developer/docs), but GGG has not reviewed or approved it. Use it at your own discretion.

- It reads the `Client.txt` log and what you copy in the game, once per copy.
- It does not access the game's memory or modify its files.
- It does not press keys or automate actions.
- It does not query the trade site's internal API. **Price** only opens the official page.

That is why it cannot read your character by itself: you have to update it by hand.

## Limitations

- Results are Path of Building estimates. For body armours with runes they are approximate.
- It does not warn you if an item leaves you without the attributes for a gem, but it shows how many you lose.
- It has been tested mostly with a Monk / Martial Artist. If something looks wrong for your class, [open an issue](https://github.com/g2vl-labs/coach-poe2/issues).

## If something fails

- **It doesn't show up:** the game has to be in windowed fullscreen. Try clicking the icon next to the clock.
- **It misses level-ups or deaths:** check `character` and `game_log` in `settings.json`. Paths need double backslashes: `"D:\\Games\\..."`.
- **It follows someone else's level or deaths:** it may have picked up a member of your party. Set your character's name in `character`.
- **The assistant doesn't answer:** open its program in a terminal and check that you are still signed in.

If it still fails, open an issue with the last lines of `coach.log`. Remove any personal data before posting them.

## Development

You need Python 3.11 or later.

```powershell
git clone https://github.com/g2vl-labs/coach-poe2.git
cd coach-poe2
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m coach_poe2     # open it
.venv\Scripts\python -m pytest         # run the tests
.\packaging\build.ps1                  # build the installer (needs Inno Setup 6)
```

The texts are in `src/coach_poe2/strings`, with one file per language.

## Contributing

Anyone can use, change and extend this project. Ideas, fixes and new features are welcome: see [how to contribute](CONTRIBUTING.md).

## Credits

- [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2), which does all the calculations.
- [Path of Assistant](https://github.com/ariftahab/path-of-assistant) (MIT), the source of the connection with Path of Building. Its license is included with the code.

## License

[MIT](LICENSE). You can use, modify and share the code, also commercially, as long as you keep the copyright notice. The parts taken from Path of Assistant keep their own MIT notice.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
