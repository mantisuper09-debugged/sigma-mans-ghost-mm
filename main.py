# main.py
import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
import asyncio
import datetime
import os
import sys

# --- Startup debug: show current dir and files (helps confirm bot folder) ---
print("BOT CURRENT DIRECTORY:", os.getcwd())
print("FILES:", os.listdir())

# ---------------- CONFIG ----------------
# Prefer reading token from environment for safety; fallback to literal TOKEN if you set it.
TOKEN = os.getenv("BOT_TOKEN", "")   # put your token here as fallback if you prefer: TOKEN = "your_token_here"
PREFIX = "~"
TICKET_CATEGORY_NAME = "Tickets"
LOG_CHANNEL_NAME = "ticket-logs"
LOCAL_LOGFILE = "ticket_logs.txt"

# Local image files (must be in same folder as script or update paths)  
PANEL_IMAGE_PATH = "ghostmm.png"
TROLL_FACE_PATH = "phonkloser.png"
MM_INFO_PATH = "areyouretarded.png"  # you asked to use this for ~mminfo

# Roles to ping when a ticket opens (IDs)
TICKET_PING_ROLES = [
    1440520942068564098,
    1440520942957756546
]

# Role to grant on mercy YES
MERCY_ROLE_ID = 1440522540752830495

# ---------------- BOT SETUP ----------------
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True

bot = commands.Bot(command_prefix=PREFIX, intents=intents, help_command=None)

# ---------------- HELPERS ----------------
async def get_or_create_log_channel(guild: discord.Guild) -> discord.TextChannel:
    ch = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if ch:
        return ch
    try:
        return await guild.create_text_channel(LOG_CHANNEL_NAME)
    except discord.Forbidden:
        print("Missing permission to create log channel")
        return None

def append_log_file(text: str):
    try:
        timestamp = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        with open(LOCAL_LOGFILE, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {text}\n")
    except Exception as e:
        print("Failed to append to local log file:", e)

async def safe_set_permissions(channel: discord.abc.GuildChannel, target, **perms):
    try:
        await channel.set_permissions(target, **perms)
        return True
    except discord.Forbidden:
        return False

def ticket_channel_name(user: discord.User) -> str:
    base = f"ticket-{user.name}".lower().replace(" ", "-")
    return base[:90]

# ---------------- MODAL ----------------
class TicketModal(Modal, title="Request a Middleman"):
    trade = TextInput(
        label="What is this trade about?",
        placeholder="e.g. Garama for 3 rainbow kitsune",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000
    )
    other = TextInput(
        label="Other party (mention or username#1234)",
        placeholder="@user or Username#1234 (optional)",
        style=discord.TextStyle.short,
        required=False,
        max_length=200
    )

    async def on_submit(self, interaction: discord.Interaction):
        await create_ticket(interaction, self.trade.value.strip(), self.other.value.strip())

# ---------------- PANEL VIEW (persistent) ----------------
class PanelView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Request a Middleman", style=discord.ButtonStyle.blurple, custom_id="panel_request_mm")
    async def open_ticket(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(TicketModal())

# ---------------- TICKET BUTTONS ----------------
class TicketButtons(View):
    def __init__(self, opener: discord.Member):
        super().__init__(timeout=None)
        self.opener = opener
        self.claimed_by = None

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.green, custom_id="ticket_claim")
    async def claim(self, interaction: discord.Interaction, button: Button):
        if "Middleman" not in [r.name for r in interaction.user.roles] and not interaction.user.guild_permissions.manage_channels:
            return await interaction.response.send_message("You don't have permission to claim tickets.", ephemeral=True)
        if self.claimed_by:
            return await interaction.response.send_message(f"Already claimed by {self.claimed_by.mention}.", ephemeral=True)
        self.claimed_by = interaction.user
        await interaction.response.send_message(f"{interaction.user.mention} claimed this ticket.")
        append_log_file(f"{interaction.user} claimed {interaction.channel.name}")

    @discord.ui.button(label="Unclaim", style=discord.ButtonStyle.gray, custom_id="ticket_unclaim")
    async def unclaim(self, interaction: discord.Interaction, button: Button):
        if self.claimed_by != interaction.user:
            return await interaction.response.send_message("You didn't claim this ticket.", ephemeral=True)
        self.claimed_by = None
        await interaction.response.send_message("Ticket unclaimed.")
        append_log_file(f"{interaction.user} unclaimed {interaction.channel.name}")

    @discord.ui.button(label="Add User", style=discord.ButtonStyle.blurple, custom_id="ticket_adduser")
    async def add_user(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("Please **mention** the user to add in this channel within 60s.", ephemeral=True)

        def check(m: discord.Message):
            return m.author == interaction.user and m.channel == interaction.channel and len(m.mentions) > 0

        try:
            msg = await bot.wait_for("message", check=check, timeout=60)
            target = msg.mentions[0]
            success = await safe_set_permissions(interaction.channel, target, read_messages=True, send_messages=True)
            if success:
                await interaction.followup.send(f"Added {target.mention} to the ticket.")
                append_log_file(f"Added {target} to {interaction.channel.name} by {interaction.user}")
            else:
                await interaction.followup.send("Bot missing permission to change channel permissions.", ephemeral=True)
        except asyncio.TimeoutError:
            await interaction.followup.send("No mention received — canceled.", ephemeral=True)

    @discord.ui.button(label="Remove User", style=discord.ButtonStyle.red, custom_id="ticket_removeuser")
    async def remove_user(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("Please **mention** the user to remove in this channel within 60s.", ephemeral=True)

        def check(m: discord.Message):
            return m.author == interaction.user and m.channel == interaction.channel and len(m.mentions) > 0

        try:
            msg = await bot.wait_for("message", check=check, timeout=60)
            target = msg.mentions[0]
            try:
                await interaction.channel.set_permissions(target, overwrite=None)
                await interaction.followup.send(f"Removed {target.mention} from the ticket.")
                append_log_file(f"Removed {target} from {interaction.channel.name} by {interaction.user}")
            except discord.Forbidden:
                await interaction.followup.send("Bot missing permission to modify permissions.", ephemeral=True)
        except asyncio.TimeoutError:
            await interaction.followup.send("No mention received — canceled.", ephemeral=True)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.secondary, custom_id="ticket_close")
    async def close(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("Closing ticket and saving transcript...", ephemeral=True)

        msgs = [m async for m in interaction.channel.history(limit=1000, oldest_first=True)]
        transcript = f"Transcript for {interaction.channel.name} (closed by {interaction.user}):\n\n"
        for m in msgs:
            created = m.created_at.strftime("%Y-%m-%d %H:%M:%S")
            transcript += f"[{created}] {m.author} ({m.author.id}): {m.content}\n"

        filename = f"{interaction.channel.name}_transcript.txt"
        try:
            with open(filename, "w", encoding="utf-8") as f:
                f.write(transcript)
        except Exception as e:
            print("Failed to write transcript:", e)

        log_ch = await get_or_create_log_channel(interaction.guild)
        if log_ch:
            try:
                await log_ch.send(content=f"📄 **Ticket Closed:** {interaction.channel.name}\n👤 **Closed by:** {interaction.user.mention}", file=discord.File(filename))
            except Exception:
                pass

        append_log_file(f"Ticket {interaction.channel.name} closed by {interaction.user} ({interaction.user.id})")
        try:
            await interaction.channel.delete()
        except discord.Forbidden:
            await interaction.followup.send("I don't have permission to delete this channel. Please remove it manually.", ephemeral=True)

# ---------------- CREATE TICKET ----------------
async def create_ticket(interaction: discord.Interaction, trade_info: str, other_party: str):
    guild = interaction.guild
    opener = interaction.user

    desired_name = ticket_channel_name(opener)
    existing = discord.utils.get(guild.text_channels, name=desired_name)
    if existing:
        try:
            await interaction.response.send_message(f"You already have an open ticket: {existing.mention}", ephemeral=True)
        except Exception:
            pass
        return

    category = discord.utils.get(guild.categories, name="🎫｜ᴛɪᴄᴋᴇᴛꜱ")
    if category is None:
        try:
            category = await guild.create_category(TICKET_CATEGORY_NAME)
        except discord.Forbidden:
            return await interaction.response.send_message("Bot missing permission to create ticket category. Ask an admin to fix bot permissions.", ephemeral=True)

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        opener: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }

    try:
        channel = await guild.create_text_channel(desired_name, category=category, overwrites=overwrites)
    except discord.Forbidden:
        return await interaction.response.send_message("Bot missing permission to create channels. Please ask an admin to grant Manage Channels.", ephemeral=True)

    # build description
    desc = (
        f"**Requested by:** {opener.mention}\n"
        f"**Trade info:** {trade_info}\n"
    )
    if other_party:
        desc += f"**Other party:** {other_party}\n"
    desc += "Please wait for a Middleman to claim this ticket."

    embed = discord.Embed(
        title="🎟️ Middleman Request",
        description=desc,
        color=discord.Color.dark_blue()
    )

    # attach thumbnail (panel image) if available
    try:
        if os.path.exists(PANEL_IMAGE_PATH):
            await channel.send(embed=embed, view=TicketButtons(opener), file=discord.File(PANEL_IMAGE_PATH, filename="panel.png"))
        else:
            await channel.send(embed=embed, view=TicketButtons(opener))
    except discord.Forbidden:
        return await interaction.response.send_message("Bot cannot send messages in the created ticket channel (missing permission).", ephemeral=True)

    ping_roles = " ".join([f"<@&{r}>" for r in TICKET_PING_ROLES])
    try:
        await channel.send(f"{ping_roles}\nA new ticket has been opened!", allowed_mentions=discord.AllowedMentions(roles=True))
    except Exception:
        pass

    try:
        await interaction.response.send_message(f"Your ticket has been created: {channel.mention}", ephemeral=True)
    except Exception:
        await interaction.followup.send(f"Your ticket has been created: {channel.mention}", ephemeral=True)

    log_ch = await get_or_create_log_channel(guild)
    if log_ch:
        embed_log = discord.Embed(title="Ticket Created", color=discord.Color.green())
        embed_log.add_field(name="Channel", value=channel.mention, inline=False)
        embed_log.add_field(name="Opener", value=f"{opener.mention} ({opener.id})", inline=False)
        embed_log.add_field(name="Trade", value=(trade_info if trade_info else "None"), inline=False)
        if other_party:
            embed_log.add_field(name="Other party", value=other_party, inline=False)
        embed_log.timestamp = datetime.datetime.utcnow()
        await log_ch.send(embed=embed_log)

    append_log_file(f"Ticket {channel.name} created by {opener} ({opener.id}). Trade: {trade_info} Other: {other_party}")

# ---------------- PANEL COMMAND ----------------
@bot.command()
@commands.has_permissions(manage_guild=True)
async def ticketpanel(ctx: commands.Context):
    embed = discord.Embed(
        title="💠 Middleman Service",
        description=(
            "To request a **Middleman**, click **Request a Middleman** below.\n\n"
            "❗ **How it works:**\n"
            "• Seller gives the item/pet to the middleman\n"
            "• Buyer pays the seller after confirmation\n"
            "• Middleman releases the item to buyer\n\n"
            "**Notes:**\n"
            "• Both traders must agree first\n"
            "• Fake tickets = punishments\n"
        ),
        color=discord.Color.from_rgb(40, 44, 52)
    )

    # try to attach local panel image
    try:
        if os.path.exists(PANEL_IMAGE_PATH):
            file = discord.File(PANEL_IMAGE_PATH, filename="panel.png")
            embed.set_image(url="attachment://panel.png")
            await ctx.send(embed=embed, view=PanelView(), file=file)
        else:
            await ctx.send(embed=embed, view=PanelView())
    except discord.Forbidden:
        await ctx.send("I don't have permission to send the panel here.")

# ---------------- MERCY VIEW ----------------
class MercyView(View):
    def __init__(self, author: discord.Member):
        super().__init__(timeout=None)
        self.author = author

    @discord.ui.button(label="YES", style=discord.ButtonStyle.green, custom_id="mercy_yes")
    async def yes_button(self, interaction: discord.Interaction, button: Button):
        role = interaction.guild.get_role(MERCY_ROLE_ID)
        if role is None:
            return await interaction.response.send_message("Role not found on this server.", ephemeral=True)
        try:
            await interaction.user.add_roles(role, reason="Accepted mercy")
        except discord.Forbidden:
            return await interaction.response.send_message("I don't have permission to assign that role.", ephemeral=True)
        await interaction.response.send_message(f"{interaction.user.mention} accepted mercy — role {role.mention} granted.")
        append_log_file(f"{interaction.user} accepted mercy and was given role {role.id}")

    @discord.ui.button(label="NO", style=discord.ButtonStyle.danger, custom_id="mercy_no")
    async def no_button(self, interaction: discord.Interaction, button: Button):
        if not interaction.guild.me.guild_permissions.ban_members:
            return await interaction.response.send_message("I don't have permission to ban members.", ephemeral=True)
        if interaction.user == interaction.guild.owner or interaction.user == interaction.guild.me:
            return await interaction.response.send_message("Cannot ban this user.", ephemeral=True)
        try:
            await interaction.guild.ban(interaction.user, reason="Chose NO on mercy prompt")
        except discord.Forbidden:
            return await interaction.response.send_message("Missing permission to ban this user.", ephemeral=True)
        await interaction.response.send_message(f"{interaction.user.mention} chose NO — user banned.")
        append_log_file(f"{interaction.user} chose NO on mercy -> banned")

# ---------------- CONFIRM VIEW ----------------
class ConfirmView(View):
    def __init__(self, author: discord.Member):
        super().__init__(timeout=None)
        self.author = author

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.green, custom_id="confirm_yes")
    async def confirm(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message(f"{interaction.user.mention} has **CONFIRMED** the action.")
        append_log_file(f"{interaction.user} confirmed an action")

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.red, custom_id="confirm_no")
    async def deny(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message(f"{interaction.user.mention} has **DENIED** the action.")
        append_log_file(f"{interaction.user} denied an action")

# ---------------- MMFEE VIEW ----------------
class MMFeeView(View):
    def __init__(self, author: discord.Member):
        super().__init__(timeout=None)
        self.author = author

    @discord.ui.button(label="Pay 100%", style=discord.ButtonStyle.primary, custom_id="mmfee_100")
    async def pay100(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("You selected **Pay 100%** — please proceed with payment instructions.")
        append_log_file(f"{interaction.user} selected Pay 100%")

    @discord.ui.button(label="Split 50/50", style=discord.ButtonStyle.secondary, custom_id="mmfee_split")
    async def split50(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("You selected **Split 50/50** — both parties should split the fee evenly.")
        append_log_file(f"{interaction.user} selected Split 50/50")

# ----------------------- PREFIX COMMANDS -----------------------
@bot.command()
async def help(ctx: commands.Context):
    embed = discord.Embed(title="📘 Help Menu", color=discord.Color.blue(), description="Here are all available commands:")
    embed.add_field(name=f"`{PREFIX}help`", value="Show this help menu.", inline=False)
    embed.add_field(name=f"`{PREFIX}mminfo`", value="Show middleman information image.", inline=False)
    embed.add_field(name=f"`{PREFIX}ticketpanel`", value="(Admin) Post the ticket panel for users to open tickets.", inline=False)
    embed.add_field(name=f"`{PREFIX}adduser @user`", value="Add a user to the ticket (or use Add User button).", inline=False)
    embed.add_field(name=f"`{PREFIX}mercy`", value="Troll prompt (YES -> role / NO -> ban).", inline=False)
    embed.add_field(name=f"`{PREFIX}confirm`", value="Show Confirm / Deny buttons (public).", inline=False)
    embed.add_field(name=f"`{PREFIX}mmfee`", value="Show fee options: Pay 100% or Split 50/50.", inline=False)
    embed.add_field(name=f"`{PREFIX}close`", value="Close this ticket (creates transcript & logs).", inline=False)
    await ctx.send(embed=embed)

@bot.command()
async def mminfo(ctx: commands.Context):
    if not os.path.exists(MM_INFO_PATH):
        await ctx.send(f"{MM_INFO_PATH} not found in the bot folder. Make sure the file is in the same directory as the bot.")
        return
    try:
        file = discord.File(MM_INFO_PATH, filename="mm_info.png")
        embed = discord.Embed(title="Matchmaking Information", color=discord.Color.blue())
        embed.set_image(url="attachment://mm_info.png")
        await ctx.send(file=file, embed=embed)
    except Exception as e:
        await ctx.send("Failed to send the mm info image. Error logged to console.")
        print("Error sending mm_info:", e)

@bot.command()
async def adduser(ctx: commands.Context, member: discord.Member = None):
    if member is None:
        return await ctx.send("Please mention a user to add (e.g. `~adduser @User`).")
    success = await safe_set_permissions(ctx.channel, member, read_messages=True, send_messages=True)
    if success:
        append_log_file(f"Added {member} to {ctx.channel.name} by {ctx.author}")
        await ctx.send(f"Added {member.mention} to this ticket.")
    else:
        await ctx.send("Missing permissions to add this user.")

@bot.command()
async def mercy(ctx: commands.Context):
    embed = discord.Embed(title="LOL GET SCAMMED BAHAHAHA", description="Press **YES** to accept or **NO** to refuse. Choose wisely.", color=discord.Color.red())
    if not os.path.exists(TROLL_FACE_PATH):
        await ctx.send(f"{TROLL_FACE_PATH} not found in the bot folder. Make sure the file is present.")
        return
    try:
        file = discord.File(TROLL_FACE_PATH, filename="troll_face.png")
        embed.set_image(url="attachment://troll_face.png")
        view = MercyView(author=ctx.author)
        await ctx.send(file=file, embed=embed, view=view)
    except Exception as e:
        await ctx.send("Failed to send the mercy image. Error logged.")
        print("Error sending mercy image:", e)

@bot.command()
async def confirm(ctx: commands.Context):
    embed = discord.Embed(title="Confirmation", description="Please confirm or deny the action below.", color=discord.Color.blurple())
    view = ConfirmView(author=ctx.author)
    await ctx.send(embed=embed, view=view)

@bot.command()
async def mmfee(ctx: commands.Context):
    embed = discord.Embed(title="MM Fee Options", description="Choose how you'd like to handle the middleman fee.", color=discord.Color.green())
    view = MMFeeView(author=ctx.author)
    await ctx.send(embed=embed, view=view)

@bot.command()
async def close(ctx: commands.Context):
    await ctx.send("⚠️ **Are you sure you want to close this ticket?** Type `yes` to confirm (20s).")

    def check(m: discord.Message):
        return m.author == ctx.author and m.channel == ctx.channel

    try:
        msg = await bot.wait_for("message", check=check, timeout=20)
    except asyncio.TimeoutError:
        return await ctx.send("Close request timed out.")

    if msg.content.lower() != "yes":
        return await ctx.send("Ticket close canceled.")

    await ctx.send("Closing ticket...")

    msgs = [m async for m in ctx.channel.history(limit=1000, oldest_first=True)]
    transcript = f"Transcript for {ctx.channel.name} (closed by {ctx.author}):\n\n"
    for m in msgs:
        timestamp = m.created_at.strftime("%Y-%m-%d %H:%M:%S")
        transcript += f"[{timestamp}] {m.author} ({m.author.id}): {m.content}\n"

    filename = f"{ctx.channel.name}_transcript.txt"
    try:
        with open(filename, "w", encoding="utf-8") as f:
            f.write(transcript)
    except Exception as e:
        print("Failed to write transcript:", e)

    log_ch = await get_or_create_log_channel(ctx.guild)
    if log_ch:
        try:
            await log_ch.send(content=f"📄 **Ticket Closed:** {ctx.channel.name}\n👤 **Closed by:** {ctx.author.mention}", file=discord.File(filename))
        except Exception:
            pass

    append_log_file(f"Ticket {ctx.channel.name} closed by {ctx.author} ({ctx.author.id})")
    try:
        await ctx.channel.delete()
    except discord.Forbidden:
        await ctx.send("I don't have permission to delete this channel.")

# ---------------- START / PERSISTENT VIEWS ----------------
@bot.event
async def on_ready():
    bot.add_view(PanelView())  # makes panel button persistent across restarts
    print(f"Bot ready — logged in as {bot.user} (id: {bot.user.id}).")

if __name__ == "__main__":
    if not TOKEN:
        print("ERROR: Put your bot token into the BOT_TOKEN environment variable or set TOKEN variable in the file before running.")
        sys.exit(1)
    if not os.path.exists(LOCAL_LOGFILE):
        try:
            open(LOCAL_LOGFILE, "w", encoding="utf-8").close()
        except Exception:
            pass
    bot.run(TOKEN)



