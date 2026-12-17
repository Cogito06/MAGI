# Contributing

Thanks for helping. Issues and pull requests are welcome in English or Chinese.

## Before you start

- For anything bigger than a small fix, open an issue first and say what you want to change and why.
- Never commit a filled-in `secrets.env`, logs, or anything from `config/` or `data/`. They are git-ignored; keep it that way.
- Do not add character images or other material you do not have the rights to.

## Working on it

```sh
pip install -r requirements.txt && npm install
python3 cli.py init                    # point it at a test Feishu app, Base and repository
python3 cli.py doctor
python3 cli.py try                     # one dry run of intake: prints, sends nothing
python3 magi.py FB-0001 --dry-run --quiet   # runs the three agents on one item without pushing or opening a PR
python3 tests/test_init.py             # the set-up wizard end to end, against fake services (Linux / macOS)
```

## Pull requests

- Keep each pull request to one change, and say in its description how you checked it.
- CI compiles every Python file, checks the JavaScript, runs the set-up wizard end to end against fake services, builds the Docker image and scans for secrets; keep it green.
- Changed `init` or `doctor`? Update `tests/test_init.py` and `tests/fake_services.py` to match.
- Code comments and prompts are in Chinese, written plainly. Keep new ones in the same style.
- Prompts are behavior: if you change one, describe what the bots will do differently.
