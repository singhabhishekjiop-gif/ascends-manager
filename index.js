const { Client, GatewayIntentBits, REST, Routes, SlashCommandBuilder, EmbedBuilder, PermissionFlagsBits } = require("discord.js");
const fs = require("node:fs");
const path = require("node:path");

const TOKEN = process.env.DISCORD_TOKEN;
const CLIENT_ID = process.env.CLIENT_ID;
const GUILD_ID = process.env.GUILD_ID;
const DATA_FILE = path.join(__dirname, "data.json");

if (!TOKEN || !CLIENT_ID) {
  console.error("Missing DISCORD_TOKEN or CLIENT_ID environment variable.");
  process.exit(1);
}

function loadData() {
  try { return JSON.parse(fs.readFileSync(DATA_FILE, "utf8")); }
  catch { return { verifications: {}, recruiterPoints: {} }; }
}
function saveData(data) {
  fs.writeFileSync(DATA_FILE, JSON.stringify(data, null, 2));
}

const commands = [
  new SlashCommandBuilder()
    .setName("verify").setDescription("Verify a member and credit the recruiter")
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addUserOption(o => o.setName("member").setDescription("Member being verified").setRequired(true))
    .addUserOption(o => o.setName("recruiter").setDescription("Recruiter who invited the member").setRequired(true))
    .addStringOption(o => o.setName("ign").setDescription("In-game name").setRequired(true).setMaxLength(64))
    .addStringOption(o => o.setName("accounttype").setDescription("Account type").setRequired(true).setMaxLength(64))
    .addStringOption(o => o.setName("app_type").setDescription("Game/app type").setRequired(true).setMaxLength(64)),
  new SlashCommandBuilder()
    .setName("points").setDescription("Check recruiter points")
    .addUserOption(o => o.setName("recruiter").setDescription("Recruiter to check (defaults to you)").setRequired(false))
].map(c => c.toJSON());

async function registerCommands() {
  const rest = new REST({ version: "10" }).setToken(TOKEN);
  const route = GUILD_ID ? Routes.applicationGuildCommands(CLIENT_ID, GUILD_ID) : Routes.applicationCommands(CLIENT_ID);
  await rest.put(route, { body: commands });
  console.log("Slash commands registered.");
}

const client = new Client({ intents: [GatewayIntentBits.Guilds] });
client.once("ready", () => console.log(`Logged in as ${client.user.tag}`));

client.on("interactionCreate", async interaction => {
  if (!interaction.isChatInputCommand()) return;

  if (interaction.commandName === "verify") {
    if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild))
      return interaction.reply({ content: "You need Manage Server permission to use this command.", ephemeral: true });

    const member = interaction.options.getUser("member", true);
    const recruiter = interaction.options.getUser("recruiter", true);
    const ign = interaction.options.getString("ign", true).trim();
    const accounttype = interaction.options.getString("accounttype", true).trim();
    const appType = interaction.options.getString("app_type", true).trim();

    if (member.bot || recruiter.bot)
      return interaction.reply({ content: "Bots cannot be verified or credited as recruiters.", ephemeral: true });
    if (member.id === recruiter.id)
      return interaction.reply({ content: "A member cannot recruit themselves.", ephemeral: true });

    const data = loadData();
    if (data.verifications[member.id])
      return interaction.reply({ content: `❌ ${member} has already been verified. Duplicate verification is blocked.`, ephemeral: true });

    data.verifications[member.id] = {
      memberId: member.id, recruiterId: recruiter.id, ign, accounttype, app_type: appType,
      verifiedBy: interaction.user.id, verifiedAt: new Date().toISOString(), guildId: interaction.guildId
    };
    data.recruiterPoints[recruiter.id] = (data.recruiterPoints[recruiter.id] || 0) + 10;
    saveData(data);

    const embed = new EmbedBuilder().setColor(0xB00020).setTitle("Member Verified")
      .addFields(
        { name: "Member", value: `${member} (${member.id})` },
        { name: "Recruiter", value: `${recruiter}`, inline: true },
        { name: "IGN", value: ign, inline: true },
        { name: "Account Type", value: accounttype, inline: true },
        { name: "App Type", value: appType, inline: true },
        { name: "Recruiter Reward", value: "+10 points", inline: true }
      ).setFooter({ text: `Verified by ${interaction.user.tag}` }).setTimestamp();

    return interaction.reply({ embeds: [embed] });
  }

  if (interaction.commandName === "points") {
    const recruiter = interaction.options.getUser("recruiter") || interaction.user;
    const points = loadData().recruiterPoints[recruiter.id] || 0;
    return interaction.reply({ content: `🏆 ${recruiter} has **${points} recruiter points**.`, ephemeral: true });
  }
});

(async () => {
  try { await registerCommands(); await client.login(TOKEN); }
  catch (error) { console.error("Bot startup failed:", error); process.exit(1); }
})();
