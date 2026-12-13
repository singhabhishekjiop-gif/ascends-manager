# Ascends Manager

A Discord recruitment verification and points bot.

## Commands
- `/verify` — Admin-only member verification; awards the recruiter 10 points.
- `/points [member]` — Show points and verified recruit count.
- `/rank` — Show your leaderboard position.
- `/leaderboard` — Show the top 10 recruiters.

## Important behavior
- A Discord member can only be verified once; duplicate verification does not award points.
- Only server administrators can run `/verify`.
- Data is stored in SQLite at `ascends.db`.
- Keep the database file on persistent storage. If the host deletes local files on restart, points may be lost.

## Run locally or on a Python host
1. Install Python 3.10+.
2. Install dependencies: `pip install -r requirements.txt`
3. Set environment variables:
   - `DISCORD_TOKEN`: bot token from Discord Developer Portal
   - `GUILD_ID`: your Discord server ID (recommended for quick slash-command sync)
   - `POINTS_PER_RECRUIT`: optional, defaults to 10
4. Start: `python bot.py`

Never commit your real bot token or a populated `.env` file.

## Discord Developer Portal setup
Create an application and bot at https://discord.com/developers/applications.
Enable the bot and invite it to your server with the `bot` and `applications.commands` scopes. Grant only the permissions it needs; Send Messages and Embed Links are sufficient for these commands. Copy the token into the host's secret/environment variable settings, not into GitHub.

## Hosting note
This repository contains the bot code; it does not itself keep the bot online. Choose a Python host that supports long-running processes and persistent disk/storage for SQLite. Free hosting availability and sleep limits vary by provider.
