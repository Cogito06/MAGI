<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero.dark.webp">
  <img alt="MAGI: user feedback in, reviewed pull requests out" src="docs/assets/readme/hero.light.webp" width="880">
</picture>

**Users report bugs in your Feishu group. MAGI turns them into pull requests.**

Three AI agents reproduce each bug, fix it and check the fix, until all three agree.<br>
You get a pull request with before/after screenshots. A person always does the merge.

[![License: MIT](https://img.shields.io/badge/license-MIT-f28a2a)](LICENSE)
[![Docker](https://img.shields.io/badge/deploy-docker%20compose-f28a2a?logo=docker&logoColor=white)](#quick-start)
[![Python](https://img.shields.io/badge/python-3.10%2B-f28a2a?logo=python&logoColor=white)](requirements.txt)
[![Feishu / Lark](https://img.shields.io/badge/Feishu%20%2F%20Lark-bots-f28a2a)](docs/feishu.en.md)
[![Codex CLI](https://img.shields.io/badge/agents-Codex%20CLI-f28a2a)](https://github.com/openai/codex)

**[How it works, in one page →](https://cogito06.github.io/MAGI/)** (in Chinese)<br>
English · [中文](README.zh-CN.md)

</div>

## What you get

- **A card for every report.** Someone fills in your feedback form, and within two minutes a card in your team group says what it is (bug, suggestion, question or noise), in one line. The card keeps updating as the work moves.
- **A pull request for every real bug.** Three [Codex](https://github.com/openai/codex) agents take turns on it. When they agree, you get a branch, a PR, and a message in the group with the cause, the fix and before/after screenshots. If they can't agree, you get a draft PR that says what's still open.
- **A bot you can ask.** "What are you working on?" "Why did FB-0142 fail?" "Does the site already have dark mode?" It answers from the feedback table, its work log, the PRs and the latest code, and says where each answer came from.
- **What users are saying, by headcount** (optional). Your team drops in screenshots of user chat groups. A second bot reads them, hides names, groups messages by topic and counts how many people said each thing.

The bots speak Chinese, and their prompts are written in Chinese.

## A day with MAGI

This is what one bug looks like from your team group. (The times are an example.)

| Time | In your team group |
|---|---|
| **10:02** | A user fills in the form: *"The export button does nothing in Safari."* |
| **10:03** | MAGI posts a card: **Bug · Export does nothing in Safari · FB-0142** |
| **10:05** | **MELCHIOR-1** reproduces it, finds the cause and plans the smallest fix |
| **10:19** | **BALTHASAR-2** makes the fix and adds a test that fails without it |
| **10:31** | MAGI runs the type check and that test itself. **CASPER-3** reads the change and sends it back once: the fix also needs to cover the keyboard shortcut |
| **10:52** | Round two passes. MAGI pushes `magi/FB-0142`, opens a pull request, and posts the cause, the fix and before/after screenshots in the group |
| **later** | You review and merge. If you leave a review comment instead, it goes back for another round on the same branch |

## Quick start

**You'll need:** a Linux machine with Docker; a Feishu or Lark app for the bot ([10-minute guide](docs/feishu.en.md)); a model API that works like OpenAI's (OpenAI itself, Azure or any compatible gateway); a GitHub repository; and a ChatGPT plan or OpenAI API key for Codex.

```sh
git clone https://github.com/Cogito06/MAGI.git && cd MAGI
docker compose run --rm magi init      # set-up wizard, about 15 minutes (the first run also builds the image)
docker compose run --rm magi doctor    # checks everything again, any time
docker compose up -d                   # runs it, and restarts it if it crashes
```

`init` walks you through eight steps and checks each answer the moment you give it:

1. **Feishu app:** prints the permissions to paste in, and checks the app can sign in
2. **Messages:** connects to Feishu for you, then waits for you to DM the bot, so you know it can hear you
3. **Team group:** lists the groups the bot is in, and the people in it; you pick by number
4. **Base:** paste the link from your browser; it creates the three tables
5. **Model API:** lists the models on your gateway and tests each one you pick
6. **Repository:** gives you a GitHub token link with the right boxes already ticked, then reads your repo to work out how to install and test it
7. **Your project:** a name and a sentence about it, for the models
8. **Codex and personas:** signs Codex in, and asks whether you want the EVA voices

Then it runs `doctor` and asks whether the agents may start fixing. Answers are saved as you go, so you can stop and pick up later. Settings end up in `./config/secrets.env`; logs, state and working copies of your repository in `./data`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/doctor.dark.webp">
  <img alt="docker compose run --rm magi doctor: one line per check of the config, model API, Feishu app, tables, group, GitHub and Codex, with how to fix anything that fails" src="docs/assets/readme/doctor.light.webp" width="880">
</picture>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/pipeline.dark.webp">
  <img alt="Feedback from a form, group chat screenshots, messages to the bot and site scans goes into sorting; bugs go through MELCHIOR-1, BALTHASAR-2 and CASPER-3 to a pull request a person merges; opinions go to the EVA-02 report in the team group" src="docs/assets/readme/pipeline.light.webp" width="880">
</picture>

Everything comes in through one place: the feedback form, screenshots of user groups, a message to the bot, or MAGI's own scans of your site. A model sorts each item, writes a one-line summary and checks whether someone already reported it.

Real bugs go to three Codex agents, named after the three MAGI computers in *Evangelion*:

| Agent | Job | Time limit |
|---|---|---|
| **MELCHIOR-1** · align | Pins down what's actually wrong, reproduces it, finds the cause, plans the smallest fix. Splits a report that mixes several problems. Asks a person only for questions of taste, risky product decisions or files it may not touch | aims for 25 minutes, 60 at most |
| **BALTHASAR-2** · build | Makes the fix, and adds a test that shows it works | 60 minutes a round |
| **CASPER-3** · verify | Reads the change after MAGI has run the checks itself, so their results can be trusted. It may not edit code: if it does, the round doesn't count | 30 minutes (60 for rework) |

They go back and forth for up to 8 rounds. MAGI never merges anything.

## Personas

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/chat.dark.webp">
  <img alt="A mock team group chat: MAGI (Rei) posts a bug card with a progress line, then a fix report with before/after screenshots and the PR; EVA-02 (Asuka) posts a digest ranking three user complaints by headcount, with a quote" src="docs/assets/readme/chat.light.webp" width="880">
</picture>

Out of the box, the two bots speak as characters from *Neon Genesis Evangelion* (1995). The fixer, MAGI, is **Rei Ayanami**: quiet, literal, finishes what she's given. The digest bot, EVA-02, is **Asuka Langley Soryu**: sharp-tongued and proud of her reports. They mention each other.

A persona is a folder of Markdown files. [`personas/eva/`](personas/eva) is the default and [`personas/plain/`](personas/plain) is a neutral voice; pick one in `init`, or copy a folder and write your own. A persona only changes the tone: facts, counts and quotes always come from the data.

The characters belong to their rights holders, and this project is not affiliated with them. Only text prompts are included, **no character images**: bring your own bot avatars.

## Settings

Everything lives in one file, `config/secrets.env`. `init` fills in what's needed, [`config.example.env`](config.example.env) explains every setting, and environment variables with the same names take priority. The ones you're most likely to change:

| Setting | What it is |
|---|---|
| `SETUP_CMD`, `TYPECHECK_CMD`, `TEST_CMD`, `FULL_TEST_CMD` | How to install your project, type-check it, run one test file, and run all tests. `init` reads these off your repo (npm, pnpm, yarn or Python); `none` skips a step |
| `OFF_LIMITS` | Files that send a change to a person instead, such as dependency files and deploy scripts |
| `REPO_NOTES`, `TEST_NOTES`, `RUN_NOTES` | Anything the agents should know. An `AGENTS.md` in your repository saying how to run the site and load test data helps most |
| `MAGI_SLOTS` | How many bugs to fix at once, each in its own working copy |
| `PREPARE_HOOK`, `SLOT_HOOK` | Commands to run before each fix, or when a new working copy is set up, such as starting a test database |

Need more than Node and Python, like Go, Rust or a database client? Build on the image: `FROM magi`, then install what you need.

## What leaves your server

- **To your model API:** feedback text and screenshots, messages sent to the bots, bits of your code when the bot looks something up, and chat screenshots for the digest. Names in chat screenshots are replaced with User A, User B and so on right after the screenshot is read; the model that reads it sees the original.
- **To Codex:** whatever the three agents read in their copy of your repository.
- **To Feishu:** cards, replies and reports in your group, and rows in your Base.
- **To GitHub:** `magi/FB-xxxx` branches, pull requests and replies to review comments. Nothing else is pushed, and nothing is merged.

## Safety

- Keys live only in `config/secrets.env`, which git ignores. The digest replaces keys and tokens in its logs with a placeholder.
- Every prompt marks feedback, screenshots and PR comments as data, not instructions.
- The agents never commit or push; MAGI does that itself. They're told not to deploy or stop processes they didn't start. Outside Docker they run in Codex's `workspace-write` sandbox; inside Docker the container is the sandbox, so don't mount anything into it beyond what `docker-compose.yml` lists.
- A change that touches `OFF_LIMITS`, or grows past `MAGI_MAX_FILES` / `MAGI_MAX_LINES`, stops and goes to a person.

## Questions

**Does my server need a public address?** No. MAGI connects out to Feishu, GitHub and your model API; nothing connects in.

**What does it cost to run?** Model calls for sorting and chat (small), plus Codex usage for each bug it fixes (the main cost). Set `MAGI_MODEL_*` to choose which model each agent uses.

**Can I pause the fixing?** `docker compose run --rm magi off` stops new fixes; reports are still sorted and posted. `on` turns them back on.

**Slack or Teams instead of Feishu?** Not today. The chat side is written for Feishu and Lark.

**Can I try it without sending anything?** `docker compose run --rm magi try` sorts the latest feedback and prints what it would do, without posting or writing anything.

## Without Docker

You'll need Python 3.10+, Node 18+, git, the [GitHub CLI](https://cli.github.com/) and the [Codex CLI](https://github.com/openai/codex).

```sh
pip install -r requirements.txt && npm install   # npm install also downloads Chromium for screenshots
python3 cli.py init
python3 cli.py run                               # or use scripts/magi.service with systemd
```

## What's in this repository

| Path | What it does |
|---|---|
| [`cli.py`](cli.py) | `init`, `doctor`, `run`, `on` / `off`, `tables`, `try` |
| [`bot.py`](bot.py) | Sorting new feedback, posting cards, the feedback table and work log |
| [`magi.py`](magi.py) | The three agents: align, fix, verify, open the PR, rework, screenshots |
| [`chat.py`](chat.py) | Chatting with the fixer bot, plus [`watch.py`](watch.py) (offers to take bugs nobody picked up) and [`prwatch.py`](prwatch.py) (follows PRs) |
| [`scan.py`](scan.py), [`shot.mjs`](shot.mjs) | Site scans and before/after screenshots, with Playwright |
| [`digest/`](digest) | The user-opinion digest, reminders, and the digest bot's chat |
| [`personas/`](personas) | Voices and skill lists for both bots |
| [`site/`](site) | The one-page overview at [cogito06.github.io/MAGI](https://cogito06.github.io/MAGI/), published by GitHub Pages |
| [`docs/`](docs) | [Feishu setup](docs/feishu.en.md), [table layout](docs/tables.md) |
| [`tests/`](tests) | The set-up wizard end to end, against a fake Feishu, model API and GitHub |

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md). Found a security problem? See [SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE). *Neon Genesis Evangelion* and its characters belong to their respective owners.
