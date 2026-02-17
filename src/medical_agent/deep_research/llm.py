from typing import Iterable, List, Mapping, MutableMapping, Optional, Sequence

from openai import AsyncOpenAI


Message = Mapping[str, str]


class LLM:
    """Minimal wrapper around OpenAI's chat completion endpoint."""

    def __init__(
        self,
        *,
        model: str = "gpt-4.1-mini",
        client: Optional[AsyncOpenAI] = None,
    ) -> None:
        self.model = model
        self.client = client or AsyncOpenAI()

    async def ask(
        self,
        *,
        messages: Sequence[Message],
        system_msgs: Optional[Iterable[str]] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """Send a basic chat completion request and return the response text."""
        chat_messages: List[MutableMapping[str, str]] = []
        for system in system_msgs or ():
            chat_messages.append({"role": "system", "content": str(system)})

        chat_messages.extend({"role": msg["role"], "content": msg["content"]} for msg in messages)

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=chat_messages,
            temperature=temperature,
        )
        message = response.choices[0].message
        return (message.content or "").strip()


__all__ = ["LLM"]
