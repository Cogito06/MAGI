# Security

MAGI holds keys to your Feishu apps, your model gateway and your GitHub repository, and it runs coding agents on your server. Please report security problems privately.

## Reporting

Use GitHub's **Report a vulnerability** button on this repository's Security tab. Do not open a public issue. Say what you found, how to reproduce it, and what it lets an attacker do. We aim to reply within a week.

## In scope

- Ways for user feedback, chat messages, screenshots or PR comments to make the bots or the agents act outside their rules (prompt injection that leads to an action).
- Keys or tokens leaking into logs, cards, PRs or the model gateway.
- Ways to make MAGI push anything other than its own `magi/FB-xxxx` branches, or to merge.

## Running it safely

- Give the GitHub token access to the one repository MAGI fixes, with Contents and Pull requests only.
- Keep `config/secrets.env` readable by its owner only (`init` sets this).
- In Docker the container is the agents' sandbox. Do not mount your home directory, the Docker socket or other secrets into it.
- Protect your base branch so that pull requests need a human review to merge.
