import os
import re
import difflib
import asyncio
import sqlite3
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import yt_dlp

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
POINTS_PER_RECRUIT = int(os.getenv("POINTS_PER_RECRUIT", "10"))
DB_PATH = os.getenv("DATABASE_PATH", "ascends.db")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ascends-manager")

intents = discord.Intents.default()
intents.members = True  # Enable Server Members Intent in the Discord Developer Portal.
intents.message_content = True  # Enable Message Content Intent to use :play prefix commands.
bot = commands.Bot(command_prefix=commands.when_mentioned_or("!", ":"), intents=intents)


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS verifications (
                member_id INTEGER PRIMARY KEY,
                member_name TEXT NOT NULL,
                recruiter_id INTEGER NOT NULL,
                recruiter_name TEXT NOT NULL,
                ign TEXT NOT NULL,
                accounttype TEXT NOT NULL,
                app_type TEXT NOT NULL,
                verified_by INTEGER NOT NULL,
                verified_at TEXT NOT NULL,
                points_awarded INTEGER NOT NULL
            )
        """)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(verifications)").fetchall()}
        if "player_type" not in columns:
            conn.execute("ALTER TABLE verifications ADD COLUMN player_type TEXT NOT NULL DEFAULT 'PvPer'")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS recruiter_points (
                recruiter_id INTEGER PRIMARY KEY,
                recruiter_name TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 0,
                recruits INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
        """)


def is_admin(interaction: discord.Interaction) -> bool:
    return bool(interaction.guild and isinstance(interaction.user, discord.Member)
                and interaction.user.guild_permissions.administrator)


async def admin_only(interaction: discord.Interaction) -> bool:
    if not is_admin(interaction):
        await interaction.response.send_message(
            "❌ Only server administrators can use this command.", ephemeral=True
        )
        return False
    return True


@bot.event
async def on_ready():
    init_db()
    try:
        if not getattr(bot, "_panel_extension_loaded", False):
            await bot.load_extension("panel")
            bot._panel_extension_loaded = True
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            bot.tree.copy_global_to(guild=guild)
            synced = await bot.tree.sync(guild=guild)
            log.info("Synced %s guild commands", len(synced))
        else:
            synced = await bot.tree.sync()
            log.info("Synced %s global commands", len(synced))
    except Exception:
        log.exception("Command sync failed")
    log.info("Logged in as %s", bot.user)


@bot.event
async def on_member_join(member: discord.Member):
    with connect_db() as conn:
        row = conn.execute(
            "SELECT setting_value FROM bot_settings WHERE setting_key = ?",
            ("welcome_channel_id",)
        ).fetchone()
    if not row:
        return

    channel = member.guild.get_channel(int(row["setting_value"]))
    if channel is None:
        log.warning("Configured welcome channel %s was not found", row["setting_value"])
        return

    embed = discord.Embed(
        title="🔥 Welcome to ASCENDS!",
        description=(
            f"Welcome to the family, {member.mention}! ❤️\n\n"
            "🎮 Find teammates, build squads, and enjoy the community.\n"
            "📜 Read the server rules and connect with other gamers!\n\n"
            f"**You are member #{member.guild.member_count}.**"
        ),
        color=discord.Color.dark_red()
    )
    if member.guild.icon:
        embed.set_thumbnail(url=member.guild.icon.url)
    embed.set_footer(text="ASCENDS • Gaming Community")
    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        log.error("Bot cannot send messages in welcome channel %s", channel.id)


@bot.tree.command(name="setwelcome", description="Set the channel for automatic welcome messages")
@app_commands.describe(channel="Channel where welcome messages should be sent")
async def setwelcome(interaction: discord.Interaction, channel: discord.TextChannel):
    if not await admin_only(interaction):
        return
    with connect_db() as conn:
        conn.execute(
            "INSERT INTO bot_settings (setting_key, setting_value) VALUES (?, ?) "
            "ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",
            ("welcome_channel_id", str(channel.id))
        )
    await interaction.response.send_message(
        f"✅ Welcome channel set to {channel.mention}.\nNew members will now receive an automatic welcome message.",
        ephemeral=True
    )


@bot.tree.command(name="disablewelcome", description="Turn off automatic welcome messages")
async def disablewelcome(interaction: discord.Interaction):
    if not await admin_only(interaction):
        return
    with connect_db() as conn:
        conn.execute(
            "DELETE FROM bot_settings WHERE setting_key = ?",
            ("welcome_channel_id",)
        )
    await interaction.response.send_message(
        "🔕 Automatic welcome messages have been disabled.",
        ephemeral=True
    )


@bot.tree.command(name="verify", description="Verify a new Ascends member and award recruiter points")
@app_commands.describe(
    member="New Discord member",
    recruiter="Member who recruited this user",
    ign="In-game name",
    accounttype="Account type",
    app_type="Game / app",
    player_type="Player type"
)
@app_commands.choices(
    accounttype=[
        app_commands.Choice(name="Premium", value="Premium"),
        app_commands.Choice(name="Cracker", value="Cracker"),
        app_commands.Choice(name="Other", value="Other")
    ],
    app_type=[
        app_commands.Choice(name="Minecraft", value="Minecraft"),
        app_commands.Choice(name="Free Fire", value="Free Fire"),
        app_commands.Choice(name="BGMI", value="BGMI"),
        app_commands.Choice(name="PUBG Mobile", value="PUBG Mobile"),
        app_commands.Choice(name="Roblox", value="Roblox"),
        app_commands.Choice(name="GTA V", value="GTA V"),
        app_commands.Choice(name="Valorant", value="Valorant"),
        app_commands.Choice(name="Fortnite", value="Fortnite"),
        app_commands.Choice(name="Call of Duty Mobile", value="Call of Duty Mobile"),
        app_commands.Choice(name="Call of Duty Warzone", value="Call of Duty Warzone"),
        app_commands.Choice(name="Apex Legends", value="Apex Legends"),
        app_commands.Choice(name="Clash of Clans", value="Clash of Clans"),
        app_commands.Choice(name="Clash Royale", value="Clash Royale"),
        app_commands.Choice(name="Among Us", value="Among Us"),
        app_commands.Choice(name="Other", value="Other")
    ],
    player_type=[
        app_commands.Choice(name="PvPer", value="PvPer"),
        app_commands.Choice(name="Grinder", value="Grinder")
    ]
)
async def verify(
    interaction: discord.Interaction,
    member: discord.Member,
    recruiter: discord.Member,
    ign: str,
    accounttype: app_commands.Choice[str],
    app_type: app_commands.Choice[str],
    player_type: app_commands.Choice[str]
):
    if not await admin_only(interaction):
        return
    # Acknowledge immediately so Discord does not time out while DB/nickname work runs.
    await interaction.response.defer()
    if member.bot:
        await interaction.followup.send("❌ Bots cannot be verified.", ephemeral=True)
        return
    if member.id == recruiter.id:
        await interaction.followup.send("❌ The member and recruiter cannot be the same person.", ephemeral=True)
        return
    if len(ign.strip()) < 1 or len(ign) > 32:
        await interaction.followup.send("❌ IGN must be between 1 and 32 characters.", ephemeral=True)
        return

    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        existing = conn.execute(
            "SELECT member_id FROM verifications WHERE member_id = ?", (member.id,)
        ).fetchone()
        if existing:
            await interaction.followup.send(
                f"⚠️ {member.mention} has already been verified. No duplicate points were awarded.",
                ephemeral=True
            )
            return

        conn.execute("""
            INSERT INTO verifications
            (member_id, member_name, recruiter_id, recruiter_name, ign, accounttype,
             app_type, player_type, verified_by, verified_at, points_awarded)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            member.id, str(member), recruiter.id, str(recruiter), ign.strip(),
            accounttype.value, app_type.value, player_type.value, interaction.user.id, now,
            POINTS_PER_RECRUIT
        ))
        conn.execute("""
            INSERT INTO recruiter_points (recruiter_id, recruiter_name, points, recruits)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(recruiter_id) DO UPDATE SET
                recruiter_name=excluded.recruiter_name,
                points=recruiter_points.points + excluded.points,
                recruits=recruiter_points.recruits + 1
        """, (recruiter.id, str(recruiter), POINTS_PER_RECRUIT))

    # Set the verified member's server nickname to AS X <IGN>.
    desired_nickname = f"AS x {ign.strip()}"[:32]
    nickname_updated = False
    try:
        await member.edit(nick=desired_nickname, reason=f"Verified by {interaction.user}")
        nickname_updated = True
    except discord.Forbidden:
        log.warning("Missing permission to change nickname for member %s", member.id)
    except discord.HTTPException:
        log.exception("Failed to change nickname for member %s", member.id)

    embed = discord.Embed(title="✅ Member Verified", color=discord.Color.dark_red())
    embed.add_field(name="Member", value=member.mention, inline=True)
    embed.add_field(name="Recruiter", value=recruiter.mention, inline=True)
    embed.add_field(name="IGN", value=discord.utils.escape_markdown(ign.strip()), inline=True)
    embed.add_field(name="Account type", value=accounttype.value, inline=True)
    embed.add_field(name="Game / App", value=app_type.value, inline=True)
    embed.add_field(name="Player Type", value=player_type.value, inline=True)
    embed.add_field(name="Recruiter reward", value=f"+{POINTS_PER_RECRUIT} points", inline=True)
    embed.add_field(
        name="Server Nickname",
        value=f"AS x {ign.strip()}" if nickname_updated else "Could not update (check bot permissions)",
        inline=False
    )
    embed.set_footer(text=f"Verified by {interaction.user}")
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="points", description="Check a recruiter's points")
@app_commands.describe(member="Jiske points dekhne hain (optional)")
async def points(interaction: discord.Interaction, member: discord.Member | None = None):
    target = member or interaction.user
    with connect_db() as conn:
        row = conn.execute(
            "SELECT points, recruits FROM recruiter_points WHERE recruiter_id = ?",
            (target.id,)
        ).fetchone()
    pts = row["points"] if row else 0
    recruits = row["recruits"] if row else 0
    await interaction.response.send_message(
        f"🏆 **{target.display_name}**\n⭐ Points: **{pts}**\n👥 Verified recruits: **{recruits}**"
    )


@bot.tree.command(name="rank", description="Check your recruitment rank")
async def rank(interaction: discord.Interaction):
    with connect_db() as conn:
        row = conn.execute(
            "SELECT points, recruits FROM recruiter_points WHERE recruiter_id = ?",
            (interaction.user.id,)
        ).fetchone()
        higher = conn.execute(
            "SELECT COUNT(*) AS n FROM recruiter_points WHERE points > ?",
            (row["points"] if row else 0,)
        ).fetchone()["n"]
    pts = row["points"] if row else 0
    recruits = row["recruits"] if row else 0
    await interaction.response.send_message(
        f"📊 **{interaction.user.display_name}**\nRank: **#{higher + 1}**\n"
        f"Points: **{pts}**\nVerified recruits: **{recruits}**"
    )


@bot.tree.command(name="leaderboard", description="Show the top 10 recruiters")
async def leaderboard(interaction: discord.Interaction):
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT recruiter_id, recruiter_name, points, recruits "
            "FROM recruiter_points ORDER BY points DESC, recruits DESC LIMIT 10"
        ).fetchall()
    if not rows:
        await interaction.response.send_message("The leaderboard is empty. Verify the first recruit to get started! 🔥")
        return
    lines = []
    for index, row in enumerate(rows, start=1):
        lines.append(
            f"**{index}.** <@{row['recruiter_id']}> — **{row['points']} pts** "
            f"({row['recruits']} recruits)"
        )
    embed = discord.Embed(
        title="🏆 ASCENDS — TOP RECRUITERS",
        description="\n".join(lines),
        color=discord.Color.dark_red()
    )
    await interaction.response.send_message(embed=embed)



# ---------------- MUSIC SYSTEM ----------------
# Optional YouTube cookies: upload a Netscape-format cookies file to the host
# (never commit it to GitHub) and set YOUTUBE_COOKIES_FILE to its full path.
YOUTUBE_COOKIES_FILE = os.getenv("YOUTUBE_COOKIES_FILE", "").strip()
YTDL_SEARCH_OPTIONS = {
    "quiet": True, "no_warnings": True, "skip_download": True,
    "extract_flat": "in_playlist", "default_search": "ytsearch10", "noplaylist": True,
    "remote_components": ["ejs:github"],
    "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
}
YTDL_STREAM_OPTIONS = {
    "quiet": True, "no_warnings": True, "format": "bestaudio/best",
    "noplaylist": True, "skip_download": True,
    "remote_components": ["ejs:github"],
    "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
}

if YOUTUBE_COOKIES_FILE:
    if os.path.isfile(YOUTUBE_COOKIES_FILE):
        YTDL_SEARCH_OPTIONS["cookiefile"] = YOUTUBE_COOKIES_FILE
        YTDL_STREAM_OPTIONS["cookiefile"] = YOUTUBE_COOKIES_FILE
        log.info("YouTube cookies file configured.")
    else:
        log.warning("YOUTUBE_COOKIES_FILE is set but the file does not exist: %s", YOUTUBE_COOKIES_FILE)
FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}
music_queues = {}
music_titles = {}

def clean_query(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()

def search_music_sync(query: str):
    with yt_dlp.YoutubeDL(YTDL_SEARCH_OPTIONS) as ydl:
        data = ydl.extract_info(f"ytsearch5:{query}", download=False)
    entries = data.get("entries") or []
    if not entries:
        return None
    def similarity(item):
        title = item.get("title", "")
        return difflib.SequenceMatcher(None, query.casefold(), title.casefold()).ratio()
    best = max(entries, key=similarity)
    video_url = best.get("webpage_url")
    if not video_url:
        video_id = best.get("id") or best.get("url")
        video_url = f"https://www.youtube.com/watch?v={video_id}" if video_id else None
    return {"title": best.get("title") or "Unknown title", "webpage_url": video_url}

def stream_info_sync(webpage_url: str):
    with yt_dlp.YoutubeDL(YTDL_STREAM_OPTIONS) as ydl:
        data = ydl.extract_info(webpage_url, download=False)
    return {"title": data.get("title") or "Unknown title",
            "stream_url": data["url"],
            "webpage_url": data.get("webpage_url") or webpage_url}

async def start_next_track(guild_id: int):
    queue = music_queues.get(guild_id, [])
    guild = bot.get_guild(guild_id)
    if not queue or guild is None:
        return
    voice = guild.voice_client
    if voice is None or not voice.is_connected():
        music_queues.pop(guild_id, None)
        return
    track = queue.pop(0)
    try:
        # Refresh the stream URL when the track starts so queued links do not expire.
        fresh_track = await asyncio.to_thread(stream_info_sync, track["webpage_url"])
        track.update(fresh_track)
        source = discord.FFmpegPCMAudio(track["stream_url"], **FFMPEG_OPTIONS)
        source = discord.PCMVolumeTransformer(source, volume=0.5)
        def after_play(error):
            if error:
                log.error("Music playback error: %s", error)
            asyncio.run_coroutine_threadsafe(start_next_track(guild_id), bot.loop)
        voice.play(source, after=after_play)
        music_titles[guild_id] = track["title"]
        text_channel = bot.get_channel(track["text_channel_id"])
        if text_channel:
            await text_channel.send(f"🎶 **Now playing:** {track['title']}")
    except Exception:
        log.exception("Could not start music track")
        await start_next_track(guild_id)

@bot.command(name="play")
async def music_play(ctx: commands.Context, *, song: str):
    if not ctx.guild:
        return await ctx.reply("❌ Music commands can only be used in a server.")
    if not ctx.author.voice or not ctx.author.voice.channel:
        return await ctx.reply("❌ Join a voice channel first.")
    query = clean_query(song)
    if not query:
        return await ctx.reply("❌ Enter a song name. Example: :play Believer")
    status = await ctx.reply(f"🔎 Searching for **{query}**...")
    try:
        result = await asyncio.to_thread(search_music_sync, query)
        if not result or not result.get("webpage_url"):
            return await status.edit(content="❌ No matching song found. Try another search.")
        track = await asyncio.to_thread(stream_info_sync, result["webpage_url"])
        track["text_channel_id"] = ctx.channel.id
        voice = ctx.guild.voice_client
        if voice and voice.is_connected():
            if voice.channel != ctx.author.voice.channel:
                return await status.edit(content="❌ I am already playing in another voice channel.")
        else:
            try:
                voice = await ctx.author.voice.channel.connect()
            except discord.Forbidden:
                return await status.edit(content="❌ I need Connect and Speak permissions in that voice channel.")
        queue = music_queues.setdefault(ctx.guild.id, [])
        if voice.is_playing() or voice.is_paused():
            queue.append(track)
            await status.edit(content=f"➕ Added to queue: **{track['title']}** (position {len(queue)})")
        else:
            queue.insert(0, track)
            await status.delete()
            await start_next_track(ctx.guild.id)
    except Exception as exc:
        log.exception("Music search/play failed")
        detail = str(exc).replace("\n", " ")[:700]
        await status.edit(content=f"❌ YouTube se audio extract nahi ho paya: {type(exc).__name__}.\n{detail}\nHosting console ka full traceback check karo; ye FFmpeg ke alawa yt-dlp/YouTube challenge bhi ho sakta hai.")

@bot.command(name="pause")
async def music_pause(ctx):
    voice = ctx.guild.voice_client if ctx.guild else None
    if voice and voice.is_playing():
        voice.pause()
        await ctx.reply("⏸️ Playback paused.")
    else:
        await ctx.reply("❌ Nothing is playing.")

@bot.command(name="resume")
async def music_resume(ctx):
    voice = ctx.guild.voice_client if ctx.guild else None
    if voice and voice.is_paused():
        voice.resume()
        await ctx.reply("▶️ Playback resumed.")
    else:
        await ctx.reply("❌ Playback is not paused.")

@bot.command(name="skip")
async def music_skip(ctx):
    voice = ctx.guild.voice_client if ctx.guild else None
    if voice and (voice.is_playing() or voice.is_paused()):
        voice.stop()
        await ctx.reply("⏭️ Skipped the current song.")
    else:
        await ctx.reply("❌ Nothing is playing.")

@bot.command(name="stop")
async def music_stop(ctx):
    voice = ctx.guild.voice_client if ctx.guild else None
    if voice:
        music_queues.pop(ctx.guild.id, None)
        music_titles.pop(ctx.guild.id, None)
        voice.stop()
        await voice.disconnect()
        await ctx.reply("⏹️ Playback stopped and I left the voice channel.")
    else:
        await ctx.reply("❌ I am not in a voice channel.")

@bot.command(name="leave")
async def music_leave(ctx):
    await music_stop(ctx)

@bot.command(name="queue")
async def music_queue(ctx):
    queue = music_queues.get(ctx.guild.id, []) if ctx.guild else []
    current = music_titles.get(ctx.guild.id)
    lines = [f"**Now playing:** {current}"] if current else []
    lines.extend(f"**{i}.** {item['title']}" for i, item in enumerate(queue[:10], start=1))
    await ctx.reply("\n".join(lines) if lines else "The music queue is empty.")

@bot.command(name="nowplaying", aliases=["np"])
async def music_nowplaying(ctx):
    current = music_titles.get(ctx.guild.id) if ctx.guild else None
    await ctx.reply(f"🎶 **Now playing:** {current}" if current else "❌ Nothing is playing.")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.reply("❌ Please provide a song name. Example: :play Believer")
    elif isinstance(error, commands.CommandNotFound):
        return
    else:
        log.error("Command error: %s", error)
        await ctx.reply("❌ Something went wrong while running that command.")
# -------------- END MUSIC SYSTEM --------------


if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN missing. Add it to your hosting environment variables.")
bot.run(TOKEN)
