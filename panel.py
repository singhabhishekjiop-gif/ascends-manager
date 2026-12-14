import discord
from discord import app_commands
from discord.ext import commands

FEATURES = {
    "verification": ("🛡️ Verification", ["verify"]),
    "welcome": ("👋 Welcome", ["setwelcome", "disablewelcome"]),
    "recruitment": ("🏆 Recruitment", ["points", "rank", "leaderboard"]),
    "music": ("🎵 Music", ["play", "pause", "resume", "skip", "stop", "leave", "queue", "nowplaying"]),
}

def get_setting(bot, key, default=None):
    with bot._panel_db() as conn:
        row = conn.execute("SELECT setting_value FROM bot_settings WHERE setting_key=?", (key,)).fetchone()
    return row["setting_value"] if row else default

def set_setting(bot, key, value):
    with bot._panel_db() as conn:
        conn.execute(
            "INSERT INTO bot_settings(setting_key,setting_value) VALUES(?,?) "
            "ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",
            (key, str(value))
        )

class SettingModal(discord.ui.Modal, title="Customize bot setting"):
    setting_key = discord.ui.TextInput(label="Setting key", placeholder="e.g. welcome_channel_id", max_length=80)
    setting_value = discord.ui.TextInput(label="New value", placeholder="Enter a channel ID, message, or number", max_length=1000, style=discord.TextStyle.paragraph)

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        key = str(self.setting_key.value).strip().lower()
        if not key or not key.replace("_", "").isalnum():
            return await interaction.response.send_message("❌ Invalid setting key.", ephemeral=True)
        set_setting(self.bot, key, self.setting_value.value)
        await interaction.response.send_message(f"✅ Saved **{key}**.", ephemeral=True)

class PanelView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=300)
        self.bot = bot
        self.current = "verification"
        self.add_item(FeatureSelect(self))

    def make_embed(self):
        title, commands_list = FEATURES[self.current]
        enabled = get_setting(self.bot, "feature_" + self.current, "1") == "1"
        embed = discord.Embed(
            title="⚙️ ASCENDS MANAGER — CONTROL PANEL",
            description="Select a module below to manage it. Changes are saved permanently.",
            color=discord.Color.dark_red()
        )
        embed.add_field(name=title, value=("🟢 ENABLED" if enabled else "🔴 DISABLED"), inline=False)
        embed.add_field(name="Commands", value=", ".join("/" + x if x not in ["play","pause","resume","skip","stop","leave","queue","nowplaying"] else ":" + x for x in commands_list), inline=False)
        embed.add_field(name="Customize", value="Use **Customize Settings** to save channel IDs, messages, point values and other settings.", inline=False)
        embed.set_footer(text="Only server administrators can use this panel.")
        return embed

    async def refresh(self, interaction):
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Enable / Disable", style=discord.ButtonStyle.success, row=1, emoji="🔁")
    async def toggle(self, interaction: discord.Interaction, button: discord.ui.Button):
        key = "feature_" + self.current
        enabled = get_setting(self.bot, key, "1") == "1"
        set_setting(self.bot, key, "0" if enabled else "1")
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Customize Settings", style=discord.ButtonStyle.primary, row=1, emoji="🛠️")
    async def customize(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SettingModal(self.bot))

class FeatureSelect(discord.ui.Select):
    def __init__(self, panel):
        self.panel = panel
        options = [
            discord.SelectOption(label=name.split(" ", 1)[1], value=key, emoji=name.split(" ", 1)[0])
            for key, (name, _) in FEATURES.items()
        ]
        super().__init__(placeholder="Choose a feature to manage...", options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        self.panel.current = self.values[0]
        await self.panel.refresh(interaction)

class ControlPanel(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="panel", description="Open the ASCENDS bot control panel")
    async def panel(self, interaction: discord.Interaction):
        if not interaction.guild or not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("❌ Only server administrators can open this panel.", ephemeral=True)
        view = PanelView(self.bot)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)

async def setup(bot):
    import sqlite3
    from pathlib import Path
    db_path = __import__("os").getenv("DATABASE_PATH", "ascends.db")
    def panel_db():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn
    bot._panel_db = panel_db

    async def tree_guard(interaction):
        if not interaction.guild or not interaction.command:
            return True
        command_name = interaction.command.name
        for feature, (_, names) in FEATURES.items():
            if command_name in names and get_setting(bot, "feature_" + feature, "1") != "1":
                await interaction.response.send_message("🔕 This feature is currently disabled by an administrator.", ephemeral=True)
                return False
        return True
    bot.tree.interaction_check = tree_guard

    async def prefix_guard(ctx):
        if not ctx.guild:
            return True
        name = ctx.command.name if ctx.command else ""
        if name in FEATURES["music"][1] and get_setting(bot, "feature_music", "1") != "1":
            await ctx.reply("🔕 Music system is currently disabled by an administrator.")
            return False
        return True
    bot.add_check(prefix_guard)
    await bot.add_cog(ControlPanel(bot))
