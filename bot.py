import os
import sqlite3
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
POINTS_PER_RECRUIT = int(os.getenv("POINTS_PER_RECRUIT", "10"))
DB_PATH = os.getenv("DATABASE_PATH", "ascends.db")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ascends-manager")

intents = discord.Intents.default()
intents.members = True  # Enable Server Members Intent in the Discord Developer Portal.
bot = commands.Bot(command_prefix="!", intents=intents)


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
    app_type="Game / app"
)
@app_commands.choices(
    accounttype=[
        app_commands.Choice(name="Premium", value="Premium"),
        app_commands.Choice(name="Cracker", value="Cracker"),
        app_commands.Choice(name="Other", value="Other")
    ],
    app_type=[
        app_commands.Choice(name="Free Fire", value="Free Fire"),
        app_commands.Choice(name="BGMI", value="BGMI"),
        app_commands.Choice(name="Other", value="Other")
    ]
)
async def verify(
    interaction: discord.Interaction,
    member: discord.Member,
    recruiter: discord.Member,
    ign: str,
    accounttype: app_commands.Choice[str],
    app_type: app_commands.Choice[str]
):
    if not await admin_only(interaction):
        return
    if member.bot:
        await interaction.response.send_message("❌ Bots cannot be verified.", ephemeral=True)
        return
    if member.id == recruiter.id:
        await interaction.response.send_message("❌ The member and recruiter cannot be the same person.", ephemeral=True)
        return
    if len(ign.strip()) < 1 or len(ign) > 32:
        await interaction.response.send_message("❌ IGN must be between 1 and 32 characters.", ephemeral=True)
        return

    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        existing = conn.execute(
            "SELECT member_id FROM verifications WHERE member_id = ?", (member.id,)
        ).fetchone()
        if existing:
            await interaction.response.send_message(
                f"⚠️ {member.mention} has already been verified. No duplicate points were awarded.",
                ephemeral=True
            )
            return

        conn.execute("""
            INSERT INTO verifications
            (member_id, member_name, recruiter_id, recruiter_name, ign, accounttype,
             app_type, verified_by, verified_at, points_awarded)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            member.id, str(member), recruiter.id, str(recruiter), ign.strip(),
            accounttype.value, app_type.value, interaction.user.id, now,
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
    desired_nickname = f"AS X {ign.strip()}"[:32]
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
    embed.add_field(name="Recruiter reward", value=f"+{POINTS_PER_RECRUIT} points", inline=True)
    embed.add_field(
        name="Server Nickname",
        value=f"AS X {ign.strip()}" if nickname_updated else "Could not update (check bot permissions)",
        inline=False
    )
    embed.set_footer(text=f"Verified by {interaction.user}")
    await interaction.response.send_message(embed=embed)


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


if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN missing. Add it to your hosting environment variables.")
bot.run(TOKEN)
