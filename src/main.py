from typing import Tuple
from dotenv import load_dotenv

load_dotenv()
from os import environ
import re
from datetime import datetime
from urllib.parse import quote
import disnake
from disnake.ext import commands
import aiohttp


intents = disnake.Intents.all()

bot = commands.Bot(
    command_prefix=commands.when_mentioned_or("!"),
    intents=intents,
    case_insensitive=True,
)
bot.load_extension("jishaku")


class ActivateView(disnake.ui.View):
    def __init__(self, host: str, api_key: str):
        super().__init__(timeout=None)
        self.host = host
        self.api_key = api_key

    async def get_or_create_user(self, discord_username: str) -> str:
        headers = {"X-API-Key": self.api_key}
        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.get(
                f"{self.host}/admin/users/by-external/{quote(discord_username, safe='')}"
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data["id"]
                elif resp.status != 404:
                    text = await resp.text()
                    raise RuntimeError(
                        f"Unexpected status {resp.status} looking up user: {text}"
                    )

            body = {
                "features": {
                    "pdf_download": {},
                    "max_download_minutes": {"value": 5},
                },
                "external_identifier": discord_username,
            }
            async with session.post(
                f"{self.host}/admin/users", json=body
            ) as resp:
                resp.raise_for_status()
                data = await resp.json()
                return data["id"]

    @disnake.ui.button(
        label="Activate WattpadDownloader",
        style=disnake.ButtonStyle.green,
        custom_id="wpd_activate",
    )
    async def activate_button(
        self, button: disnake.ui.Button, interaction: disnake.MessageInteraction
    ):
        await interaction.response.defer(ephemeral=True)

        try:
            uuid = await self.get_or_create_user(interaction.author.name)
            link = f"{self.host}/activate/{uuid}"

            embed = disnake.Embed(
                title="Your Activation Link",
                description=f"Click the link below to activate your WattpadDownloader access.\n\n{link}",
                color=disnake.Color.green(),
            )
            try:
                await interaction.author.send(embed=embed)
                await interaction.followup.send(
                    "Check your DMs for your activation link!", ephemeral=True
                )
            except disnake.Forbidden:
                await interaction.followup.send(
                    "I couldn't send you a DM. Please enable DMs from server members and try again.",
                    ephemeral=True,
                )
        except Exception as e:
            print(f"AuthCog: Error generating activation link: {e}")
            await interaction.followup.send(
                "Something went wrong. Please try again later.",
                ephemeral=True,
            )


class MessageToStoryCog(commands.Cog):
    """Check message content for Story or Part IDs/URLs."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.headers = {"user-agent": "WPDBot"}
        self.host = environ.get("WPD_HOST", "https://wpd.my").rstrip("/")

        self.story_pattern = r"wattpad\.com/story/(\d+)"
        self.part_pattern = r"wattpad\.com/(\d+)"

    async def get_story_from_part(self, part_id: int) -> dict:
        """Retrieve a Story from a Part ID."""
        async with aiohttp.ClientSession(
            headers=self.headers, raise_for_status=True
        ) as session:
            async with session.get(
                f"https://www.wattpad.com/api/v3/story_parts/{part_id}?fields=groupId,group(cover,readCount,voteCount,commentCount,modifyDate,numParts,language(name),user(name),completed,mature,title,parts(id))"
            ) as response:
                data = await response.json()
                return data

    async def get_story(self, story_id: int) -> dict:
        """Retrieve a Story from a Story ID."""
        async with aiohttp.ClientSession(
            headers=self.headers, raise_for_status=True
        ) as session:
            async with session.get(
                f"https://www.wattpad.com/api/v3/stories/{story_id}?fields=id,cover,readCount,voteCount,commentCount,modifyDate,numParts,language(name),user(name),completed,mature,title,parts(id)"
            ) as response:
                data = await response.json()
                return data

    def create_embed(self, story: dict) -> disnake.Embed:
        short = f"👀 {story['readCount']} Reads  |  ⭐ {story['voteCount']} Votes |  🗨️ {story['commentCount']} Comments\n"
        short += f"🔖 {story['numParts']} Parts\n"

        short += f"🌏 {story['language']['name']}\n"

        last_updated = int(
            datetime.strptime(story["modifyDate"], "%Y-%m-%dT%H:%M:%SZ").strftime("%s")
        )
        if story["completed"]:
            short += f"✅ Completed on <t:{last_updated}:D>\n"
        else:
            short += f"🚧 Updated on <t:{last_updated}:D>\n"
        if story["mature"]:
            short += "🚸 Mature\n"

        short += f"👤 {story['user']['name']}\n"

        embed = disnake.Embed(
            title=story["title"],
            description=short,
            color=disnake.Color.orange(),  # Would be sick if I could get the dominant color of the cover, but that's a lot of work (download the cover and additional dependency: PIL)
        )
        # embed.add_field(name="Description", value=story["description"])  # Too much variation, doesn't look good

        embed.set_image(url=story["cover"])

        # embed.set_author(name=story["user"]["name"], icon_url=story["user"]["avatar"])

        embed.set_footer(text="")

        embed.add_field(name="\u200b", value="Was this helpful? React with 👍 or 👎")

        return embed

    @commands.Cog.listener(name="on_message")
    async def on_message(self, message: disnake.Message):
        if message.author.bot:
            return

        story_ids, part_ids = (
            set(re.findall(self.story_pattern, message.content)),
            set(re.findall(self.part_pattern, message.content)),
        )

        if not story_ids and not part_ids:
            return

        skip_part_ids = []
        embeds = {}  # story_id: disnake.Embed

        for story_id in story_ids:
            data = await self.get_story(story_id)
            embed = self.create_embed(data)
            skip_part_ids = skip_part_ids + [int(part["id"]) for part in data["parts"]]
            embeds[data["id"]] = embed

        for part_id in part_ids:
            if part_id in skip_part_ids:
                continue
            data = await self.get_story_from_part(part_id)
            embed = self.create_embed(data["group"])
            skip_part_ids = skip_part_ids + [
                int(part["id"]) for part in data["group"]["parts"]
            ]
            embeds[data["groupId"]] = embed

        for story_id, embed in embeds.items():
            to_react = await message.reply(
                embed=embed,
                components=[
                    disnake.ui.Button(
                        label="Download",
                        url=f"{self.host}/download/{story_id}?bot=true",
                        style=disnake.ButtonStyle.primary,
                    ),
                    disnake.ui.Button(
                        label="Download with Images",
                        url=f"{self.host}/download/{story_id}?bot=true&download_images=true",
                        style=disnake.ButtonStyle.green,
                    ),
                    disnake.ui.Button(
                        label="Wattpad",
                        url=f"https://wattpad.com/story/{story_id}",
                        style=disnake.ButtonStyle.primary,
                    ),
                ],
            )
            await to_react.add_reaction("👍")
            await to_react.add_reaction("👎")


class Commands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.slash_command(
        name="info",
        description="Information on the Bot",
    )
    async def info(self, interaction: disnake.GuildCommandInteraction):
        """Slash Command Handler for the Info Command."""
        embed = disnake.Embed(title="WPD Bot", color=disnake.Color.dark_magenta())
        description = "Big thanks to <@719663601060806736> for the idea and original implementation. Star his work [here](<https://github.com/AaronBenDaniel/wattpadDownloaderDiscordBot>).\n\nIf you'd like to support me, star the code [here](<https://github.com/TheOnlyWayUp/WPDBot>) and add the bot to your server!"

        embed.description = description

        embed.set_footer(text="TheOnlyWayUp ©️ 2024")

        await interaction.send(
            embed=embed,
            components=[
                disnake.ui.Button(
                    label="Add the Bot",
                    url="https://discord.com/oauth2/authorize?client_id=1292173380065296395&permissions=274878285888&scope=bot%20applications.commands",
                    style=disnake.ButtonStyle.green,
                )
            ],
        )


class AuthCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.host = environ.get("WPD_HOST", "https://wpd.my").rstrip("/")
        self.api_key = environ["ADMIN_API_KEY"]
        self.server_id = int(environ["SERVER_ID"])
        self.channel_id = int(environ["CHANNEL_ID"])
        self.view = None
        self._view_registered = False

    @commands.Cog.listener()
    async def on_ready(self):
        if not self._view_registered:
            self.view = ActivateView(self.host, self.api_key)
            self.bot.add_view(self.view)
            self._view_registered = True

        guild = self.bot.get_guild(self.server_id)
        if guild is None:
            print(f"AuthCog: Guild {self.server_id} not found")
            return

        channel = guild.get_channel(self.channel_id)
        if channel is None:
            print(f"AuthCog: Channel {self.channel_id} not found")
            return

        existing = None
        async for message in channel.history(limit=50):
            if message.author == self.bot.user and message.components:
                for action_row in message.components:
                    for component in action_row.children:
                        if getattr(component, "custom_id", None) == "wpd_activate":
                            existing = message
                            break
                    if existing:
                        break
            if existing:
                break

        if existing is None:
            embed = disnake.Embed(
                title="Activate WattpadDownloader",
                description="Click the button below to receive your activation link.",
                color=disnake.Color.green(),
            )
            await channel.send(embed=embed, view=self.view)
            print("AuthCog: Posted activation message")
        else:
            print("AuthCog: Activation message already exists")

    @commands.Cog.listener()
    async def on_member_join(self, member: disnake.Member):
        if member.guild.id != self.server_id:
            return
        if member.bot:
            return

        try:
            uuid = await self.view.get_or_create_user(member.name)
            link = f"{self.host}/activate/{uuid}"

            embed = disnake.Embed(
                title="Welcome!",
                description=f"Click the link below to activate your WattpadDownloader access.\n\n{link}",
                color=disnake.Color.green(),
            )
            await member.send(embed=embed)
        except disnake.Forbidden:
            print(f"AuthCog: Could not DM {member.name} (DMs disabled)")
        except Exception as e:
            print(f"AuthCog: Error processing member join for {member.name}: {e}")


bot.add_cog(MessageToStoryCog(bot))
bot.add_cog(Commands(bot))

_server_id = environ.get("SERVER_ID")
_channel_id = environ.get("CHANNEL_ID")
_admin_api_key = environ.get("ADMIN_API_KEY")
if _server_id and _channel_id and _admin_api_key:
    bot.add_cog(AuthCog(bot))
else:
    print("AuthCog: SERVER_ID, CHANNEL_ID, or ADMIN_API_KEY not set. Auth features disabled.")


@bot.event
async def on_ready():
    print("ready", bot.user)


bot.run(environ["TOKEN"])
