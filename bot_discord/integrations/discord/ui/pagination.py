from dataclasses import dataclass

import discord

from bot_discord.integrations.discord.ui.interaction import (
    safe_edit_message,
    safe_followup_send,
    safe_send_message,
)


MAX_EMBED_DESCRIPTION_CHARS = 3500


@dataclass(frozen=True, slots=True)
class Page:
    title: str
    description: str


def paginate_lines(
    *,
    title: str,
    lines: list[str],
    empty_message: str,
    max_description_chars: int = MAX_EMBED_DESCRIPTION_CHARS,
) -> list[Page]:
    """Split line-oriented content into embed-sized pages.

    This is used for Discord command responses that can grow past the message
    limit. The goal is to preserve readable list output while keeping page
    generation deterministic and reusable across command groups.
    """

    if not lines:
        return [Page(title=title, description=empty_message)]

    pages: list[Page] = []
    current_lines: list[str] = []
    current_length = 0

    for line in lines:
        line_length = len(line) + (1 if current_lines else 0)
        if current_lines and current_length + line_length > max_description_chars:
            pages.append(Page(title=title, description="\n".join(current_lines)))
            current_lines = [line]
            current_length = len(line)
            continue

        current_lines.append(line)
        current_length += line_length

    if current_lines:
        pages.append(Page(title=title, description="\n".join(current_lines)))

    return pages


class PaginatedEmbedView(discord.ui.View):
    _interaction_scope = "paginated_embed_view"

    def __init__(
        self,
        *,
        author_id: int,
        pages: list[Page],
        colour: discord.Colour | None = None,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.pages = pages
        self.colour = colour or discord.Colour.blurple()
        self.index = 0
        self._sync_buttons()

    def _build_embed(self) -> discord.Embed:
        page = self.pages[self.index]
        embed = discord.Embed(
            title=page.title,
            description=page.description,
            colour=self.colour,
        )
        embed.set_footer(text=f"Pagina {self.index + 1}/{len(self.pages)}")
        return embed

    def _sync_buttons(self) -> None:
        has_multiple_pages = len(self.pages) > 1
        self.previous_button.disabled = not has_multiple_pages or self.index == 0
        self.next_button.disabled = (
            not has_multiple_pages or self.index >= len(self.pages) - 1
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Apenas quem executou o comando pode navegar nesta paginacao.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary)
    async def previous_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.index -= 1
        self._sync_buttons()
        await safe_edit_message(
            self._interaction_scope,
            interaction,
            embed=self._build_embed(),
            view=self,
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.primary)
    async def next_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.index += 1
        self._sync_buttons()
        await safe_edit_message(
            self._interaction_scope,
            interaction,
            embed=self._build_embed(),
            view=self,
        )

    @discord.ui.button(label="Fechar", style=discord.ButtonStyle.danger)
    async def close_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.stop()
        await safe_edit_message(self._interaction_scope, interaction, view=None)

    async def send(self, interaction: discord.Interaction, *, ephemeral: bool) -> None:
        self._sync_buttons()
        kwargs = {
            "embed": self._build_embed(),
            "ephemeral": ephemeral,
        }
        if len(self.pages) > 1:
            kwargs["view"] = self
        await safe_followup_send(self._interaction_scope, interaction, **kwargs)
