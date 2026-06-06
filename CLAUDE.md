# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

WPDBot is a Discord bot that detects Wattpad story/part links and IDs in messages, fetches metadata from the Wattpad API, and replies with rich embeds containing story info and download buttons. It integrates with the [WattpadDownloader](https://github.com/TheOnlyWayUp/WattpadDownloader) service (hosted at `wpd.my`) for EPUB downloads.

## Running

```bash
# Install dependencies
pip install -r requirements.txt

# Run the bot (requires TOKEN env var — see .env_template)
cd src && python3 main.py

# Or via Docker
docker build -t wpdbot .
docker run --env TOKEN=<discord-bot-token> wpdbot
```

The bot requires the `TOKEN` environment variable (Discord bot token). Copy `.env_template` to `.env` and fill it in. The `.env` file is loaded by `python-dotenv` at the top of `main.py`.

## Architecture

Single-file bot in `src/main.py` using the **disnake** library (a Discord.py fork). Two cogs are registered on the bot:

- **MessageToStoryCog** — Listens to `on_message`, extracts Wattpad story IDs (`/story/<id>`) and part IDs (`/<id>`) via regex, fetches metadata from the Wattpad v3 API (`wattpad.com/api/v3/`), builds embeds with `create_embed()`, and replies with download buttons pointing to the WPD host.
- **Commands** — Houses the `/info` slash command.

The bot also loads the **jishaku** extension (`disnake-jishaku`) for debugging/admin commands.

## Key Details

- The WPD download host URL is configured via the `WPD_HOST` env var (defaults to `https://wpd.my`).
- Story lookups deduplicate: if a story link and one of its part links both appear in the same message, the part is skipped to avoid duplicate embeds.
- Bot uses `Intents.all()` — requires the Members and Message Content privileged intents enabled in the Discord developer portal.
- Command prefix is `!` or mention; case-insensitive.
- No test suite or linter configuration exists in the repo.
