from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from domain.action_specs import (
    BAN_DELETE_MESSAGE_SECONDS_MAX,
    BAN_DELETE_MESSAGE_SECONDS_MIN,
    MUTE_DURATION_SECONDS_MAX,
    MUTE_DURATION_SECONDS_MIN,
)


class DiscordActionError(RuntimeError):
    """Base error for Discord action execution failures."""


class DiscordActionHTTPError(DiscordActionError):
    def __init__(
        self,
        *,
        method: str,
        path: str,
        status_code: int,
        message: str,
        code: int | None = None,
    ) -> None:
        self.method = method
        self.path = path
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        code_suffix = f" code={self.code}" if self.code is not None else ""
        return (
            f"Discord API request failed: {self.method} {self.path} "
            f"status={self.status_code}{code_suffix} message={self.message}"
        )


class DiscordActionExecutor:
    BASE_URL = "https://discord.com/api/v10"
    ADMINISTRATOR_PERMISSION = 0x8
    PERMISSION_BITS = {
        "kick_members": 0x2,
        "ban_members": 0x4,
        "manage_roles": 0x10000000,
        "moderate_members": 0x10000000000,
    }

    def __init__(
        self,
        token: str,
        *,
        client: httpx.AsyncClient | None = None,
        max_retries: int = 3,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._token = token
        self._client = client
        self._owns_client = client is None
        self._max_retries = max_retries
        self._timeout_seconds = timeout_seconds
        self._bot_user_id: int | None = None

    async def __aenter__(self) -> DiscordActionExecutor:
        self._ensure_client()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def ban_user(
        self,
        guild_id: int,
        user_id: int,
        *,
        delete_message_seconds: int = 0,
        reason: str | None = None,
    ) -> None:
        if not BAN_DELETE_MESSAGE_SECONDS_MIN <= delete_message_seconds <= BAN_DELETE_MESSAGE_SECONDS_MAX:
            raise ValueError(
                "delete_message_seconds deve estar entre "
                f"{BAN_DELETE_MESSAGE_SECONDS_MIN} e {BAN_DELETE_MESSAGE_SECONDS_MAX}."
            )
        if await self.member_has_administrator_permission(guild_id, user_id):
            return

        await self._request(
            "PUT",
            f"/guilds/{guild_id}/bans/{user_id}",
            json={"delete_message_seconds": delete_message_seconds},
            reason=reason,
            expected_statuses={204},
        )

    async def kick_user(
        self,
        guild_id: int,
        user_id: int,
        *,
        reason: str | None = None,
    ) -> None:
        if await self.member_has_administrator_permission(guild_id, user_id):
            return

        await self._request(
            "DELETE",
            f"/guilds/{guild_id}/members/{user_id}",
            reason=reason,
            expected_statuses={204},
        )

    async def timeout_user(
        self,
        guild_id: int,
        user_id: int,
        *,
        duration_seconds: int,
        reason: str | None = None,
    ) -> None:
        if not MUTE_DURATION_SECONDS_MIN <= duration_seconds <= MUTE_DURATION_SECONDS_MAX:
            raise ValueError(
                "duration_seconds deve estar entre "
                f"{MUTE_DURATION_SECONDS_MIN} e {MUTE_DURATION_SECONDS_MAX}."
            )
        if await self.member_has_administrator_permission(guild_id, user_id):
            return

        until = datetime.now(UTC) + timedelta(seconds=duration_seconds)
        await self._request(
            "PATCH",
            f"/guilds/{guild_id}/members/{user_id}",
            json={"communication_disabled_until": until.isoformat()},
            reason=reason,
            expected_statuses={200},
        )

    async def remove_timeout(
        self,
        guild_id: int,
        user_id: int,
        *,
        reason: str | None = None,
    ) -> None:
        await self._request(
            "PATCH",
            f"/guilds/{guild_id}/members/{user_id}",
            json={"communication_disabled_until": None},
            reason=reason,
            expected_statuses={200},
        )

    async def add_role(
        self,
        guild_id: int,
        user_id: int,
        role_id: int,
        *,
        reason: str | None = None,
    ) -> None:
        await self._request(
            "PUT",
            f"/guilds/{guild_id}/members/{user_id}/roles/{role_id}",
            reason=reason,
            expected_statuses={204},
        )

    async def remove_role(
        self,
        guild_id: int,
        user_id: int,
        role_id: int,
        *,
        reason: str | None = None,
    ) -> None:
        await self._request(
            "DELETE",
            f"/guilds/{guild_id}/members/{user_id}/roles/{role_id}",
            reason=reason,
            expected_statuses={204},
        )

    async def _delete_message(
        self,
        channel_id: int,
        message_id: int,
        *,
        reason: str | None = None,
    ) -> None:
        try:
            await self._request(
                "DELETE",
                f"/channels/{channel_id}/messages/{message_id}",
                reason=reason,
                expected_statuses={204},
            )
        except DiscordActionHTTPError as exc:
            if exc.status_code == 404 and exc.code == 10008:
                return
            raise

    async def delete_messages(
        self,
        channel_id: int,
        message_ids: list[int],
        *,
        reason: str | None = None,
    ) -> None:
        unique_message_ids = list(dict.fromkeys(message_ids))
        if not unique_message_ids:
            return

        if len(unique_message_ids) == 1:
            await self._delete_message(
                channel_id,
                unique_message_ids[0],
                reason=reason,
            )
            return

        for index in range(0, len(unique_message_ids), 100):
            chunk = unique_message_ids[index : index + 100]
            if len(chunk) == 1:
                await self._delete_message(channel_id, chunk[0], reason=reason)
                continue

            await self._request(
                "POST",
                f"/channels/{channel_id}/messages/bulk-delete",
                json={"messages": [str(message_id) for message_id in chunk]},
                reason=reason,
                expected_statuses={204},
            )

    async def send_channel_message(
        self,
        channel_id: int,
        content: str,
        *,
        allowed_user_mentions: list[int] | None = None,
        allowed_role_mentions: list[int] | None = None,
    ) -> dict[str, Any]:
        content = content.strip()
        if not content:
            raise ValueError("content nao pode ser vazio.")
        if len(content) > 2000:
            raise ValueError("content nao pode ter mais de 2000 caracteres.")

        payload: dict[str, Any] = {
            "content": content,
            "allowed_mentions": self._build_allowed_mentions(
                allowed_user_mentions=allowed_user_mentions,
                allowed_role_mentions=allowed_role_mentions,
            ),
        }
        data = await self._request(
            "POST",
            f"/channels/{channel_id}/messages",
            json=payload,
            expected_statuses={200},
        )
        return data if isinstance(data, dict) else {}

    async def send_channel_embed(
        self,
        channel_id: int,
        embed: dict[str, Any],
        *,
        content: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "embeds": [embed],
            "allowed_mentions": {"parse": []},
        }
        if content is not None:
            payload["content"] = content[:2000]

        data = await self._request(
            "POST",
            f"/channels/{channel_id}/messages",
            json=payload,
            expected_statuses={200},
        )
        return data if isinstance(data, dict) else {}

    async def edit_channel_embed(
        self,
        channel_id: int,
        message_id: str,
        embed: dict[str, Any],
        *,
        content: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "embeds": [embed],
            "allowed_mentions": {"parse": []},
        }
        if content is not None:
            payload["content"] = content[:2000]

        data = await self._request(
            "PATCH",
            f"/channels/{channel_id}/messages/{message_id}",
            json=payload,
            expected_statuses={200},
        )
        return data if isinstance(data, dict) else {}

    async def send_dm(
        self,
        user_id: int,
        content: str,
    ) -> dict[str, Any]:
        content = content.strip()
        if not content:
            raise ValueError("content nao pode ser vazio.")
        if len(content) > 2000:
            raise ValueError("content nao pode ter mais de 2000 caracteres.")

        dm_channel = await self._request(
            "POST",
            "/users/@me/channels",
            json={"recipient_id": str(user_id)},
            expected_statuses={200},
        )
        if not isinstance(dm_channel, dict) or not dm_channel.get("id"):
            raise DiscordActionError(f"Discord API did not return a DM channel for user {user_id}.")

        data = await self._request(
            "POST",
            f"/channels/{dm_channel['id']}/messages",
            json={
                "content": content,
                "allowed_mentions": {"parse": []},
            },
            expected_statuses={200},
        )
        return data if isinstance(data, dict) else {}

    async def member_has_administrator_permission(
        self,
        guild_id: int,
        user_id: int,
    ) -> bool:
        guild = await self._request(
            "GET",
            f"/guilds/{guild_id}",
            expected_statuses={200},
        )
        if isinstance(guild, dict) and str(guild.get("owner_id")) == str(user_id):
            return True

        member = await self._request(
            "GET",
            f"/guilds/{guild_id}/members/{user_id}",
            expected_statuses={200},
        )
        if not isinstance(member, dict):
            return False

        member_role_ids = {
            str(role_id)
            for role_id in member.get("roles", [])
            if role_id is not None
        }
        member_role_ids.add(str(guild_id))

        roles = await self._request(
            "GET",
            f"/guilds/{guild_id}/roles",
            expected_statuses={200},
        )
        if not isinstance(roles, list):
            return False

        for role in roles:
            if not isinstance(role, dict) or str(role.get("id")) not in member_role_ids:
                continue
            try:
                permissions = int(str(role.get("permissions", "0")))
            except ValueError:
                continue
            if permissions & self.ADMINISTRATOR_PERMISSION:
                return True

        return False

    async def bot_missing_guild_permissions(
        self,
        guild_id: int,
        permissions: tuple[str, ...],
    ) -> list[str]:
        bot_user_id = await self._get_bot_user_id()
        guild = await self._request(
            "GET",
            f"/guilds/{guild_id}",
            expected_statuses={200},
        )
        if isinstance(guild, dict) and str(guild.get("owner_id")) == str(bot_user_id):
            return []

        member = await self._request(
            "GET",
            f"/guilds/{guild_id}/members/{bot_user_id}",
            expected_statuses={200},
        )
        if not isinstance(member, dict):
            return list(permissions)

        member_role_ids = {
            str(role_id)
            for role_id in member.get("roles", [])
            if role_id is not None
        }
        member_role_ids.add(str(guild_id))

        roles = await self._request(
            "GET",
            f"/guilds/{guild_id}/roles",
            expected_statuses={200},
        )
        if not isinstance(roles, list):
            return list(permissions)

        permission_value = 0
        for role in roles:
            if not isinstance(role, dict) or str(role.get("id")) not in member_role_ids:
                continue
            try:
                permission_value |= int(str(role.get("permissions", "0")))
            except ValueError:
                continue

        if permission_value & self.ADMINISTRATOR_PERMISSION:
            return []

        missing: list[str] = []
        for permission in permissions:
            bit = self.PERMISSION_BITS.get(permission)
            if bit is None or not permission_value & bit:
                missing.append(permission)
        return missing

    async def bot_role_hierarchy_error(
        self,
        guild_id: int,
        role_id: int,
    ) -> str | None:
        bot_user_id = await self._get_bot_user_id()
        member = await self._request(
            "GET",
            f"/guilds/{guild_id}/members/{bot_user_id}",
            expected_statuses={200},
        )
        roles = await self._request(
            "GET",
            f"/guilds/{guild_id}/roles",
            expected_statuses={200},
        )
        if not isinstance(member, dict) or not isinstance(roles, list):
            return "Nao consegui validar a hierarquia do cargo selecionado."

        roles_by_id = {
            str(role.get("id")): role
            for role in roles
            if isinstance(role, dict) and role.get("id") is not None
        }
        target_role = roles_by_id.get(str(role_id))
        if target_role is None:
            return "Cargo selecionado nao encontrado."
        if str(role_id) == str(guild_id):
            return "O cargo @everyone nao pode ser usado nesta acao."

        bot_role_ids = {
            str(role_id)
            for role_id in member.get("roles", [])
            if role_id is not None
        }
        bot_role_ids.add(str(guild_id))
        bot_top_position = max(
            (
                int(role.get("position", 0))
                for role_id, role in roles_by_id.items()
                if role_id in bot_role_ids
            ),
            default=0,
        )
        target_position = int(target_role.get("position", 0))
        if target_position >= bot_top_position:
            return "O cargo do bot precisa estar acima do cargo selecionado na hierarquia do Discord."
        return None

    async def _get_bot_user_id(self) -> int:
        if self._bot_user_id is not None:
            return self._bot_user_id

        user = await self._request(
            "GET",
            "/users/@me",
            expected_statuses={200},
        )
        if not isinstance(user, dict) or user.get("id") is None:
            raise DiscordActionError("Discord API did not return the current bot user.")

        self._bot_user_id = int(str(user["id"]))
        return self._bot_user_id

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                timeout=self._timeout_seconds,
            )
        return self._client

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        reason: str | None = None,
        expected_statuses: set[int],
    ) -> Any:
        client = self._ensure_client()
        headers = self._headers(reason=reason)

        for attempt in range(self._max_retries + 1):
            response = await client.request(method, path, json=json, headers=headers)
            if response.status_code in expected_statuses:
                return self._response_data(response)

            if response.status_code == 429 and attempt < self._max_retries:
                retry_after = self._retry_after(response)
                await asyncio.sleep(retry_after)
                continue

            if response.status_code >= 500 and attempt < self._max_retries:
                await asyncio.sleep(1 + attempt * 2)
                continue

            self._raise_http_error(method, path, response)

        raise DiscordActionError(f"Discord API request exhausted retries: {method} {path}")

    def _headers(self, *, reason: str | None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bot {self._token}",
            "Content-Type": "application/json",
        }
        if reason:
            headers["X-Audit-Log-Reason"] = quote(reason, safe="")
        return headers

    @staticmethod
    def _build_allowed_mentions(
        *,
        allowed_user_mentions: list[int] | None,
        allowed_role_mentions: list[int] | None,
    ) -> dict[str, Any]:
        allowed_mentions: dict[str, Any] = {"parse": []}
        if allowed_user_mentions:
            allowed_mentions["users"] = [str(user_id) for user_id in allowed_user_mentions]
        if allowed_role_mentions:
            allowed_mentions["roles"] = [str(role_id) for role_id in allowed_role_mentions]
        return allowed_mentions

    @staticmethod
    def _response_data(response: httpx.Response) -> Any:
        if not response.content:
            return None
        return response.json()

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        try:
            data = response.json()
        except ValueError:
            return 1.0

        retry_after = data.get("retry_after", 1.0)
        try:
            return float(retry_after)
        except (TypeError, ValueError):
            return 1.0

    @staticmethod
    def _raise_http_error(method: str, path: str, response: httpx.Response) -> None:
        message = response.text
        code = None
        try:
            data = response.json()
        except ValueError:
            data = None

        if isinstance(data, dict):
            message = str(data.get("message") or message)
            raw_code = data.get("code")
            code = raw_code if isinstance(raw_code, int) else None

        raise DiscordActionHTTPError(
            method=method,
            path=path,
            status_code=response.status_code,
            message=message,
            code=code,
        )
