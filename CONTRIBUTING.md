# Contributing

Everyone is welcome to use, change, extend and share Coach PoE2. You don't need to ask for permission: the code is under the [MIT License](LICENSE).

You can write issues and pull requests in English or Spanish.

## Report a problem or suggest something

[Open an issue](https://github.com/g2vl-labs/coach-poe2/issues). For a problem, include your version, your class and the last lines of `coach.log`, without personal data.

## Send a change

1. Fork the repository and create a branch.
2. Set up the project as explained in [Development](README.md#development).
3. Make your change. Add a test if it changes what the program does.
4. Run `ruff check .`, `ruff format .` and `pytest`.
5. Open a pull request that says what changes and why.

For a large change, open an issue first so we can agree on the approach.

Texts shown to the player go in both `src/coach_poe2/strings/en.py` and `es.py`.

## What can't be accepted here

These keep the tool within GGG's policy and protect the people who use it:

- Reading the game's memory, changing its files or pressing keys.
- Calling the trade site's internal API.
- Asking for passwords, or using API keys or other people's sessions.

## License of contributions

By sending a change you agree to publish it under the MIT License.
