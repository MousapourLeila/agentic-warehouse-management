from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Literal, Sequence


Role = Literal["user", "assistant", "tool", "system"]


@dataclass
class Message:
    role: Role
    content: str


@dataclass
class ConversationTurn:
    user: Message
    assistant: Message | None = None
    tool_results: List[Message] = field(default_factory=list)


@dataclass
class ConversationMemory:
    """In-memory transcript for the current session.

    This keeps the surface area intentionally small. If needed, this could
    later be swapped for a persistent store without changing callers.
    """

    system_prompt: str
    turns: List[ConversationTurn] = field(default_factory=list)

    def add_user_message(self, content: str) -> None:
        self.turns.append(ConversationTurn(user=Message(role="user", content=content)))

    def add_assistant_message(self, content: str) -> None:
        if not self.turns:
            raise RuntimeError("Cannot add assistant message before a user turn.")
        self.turns[-1].assistant = Message(role="assistant", content=content)

    def add_tool_message(self, content: str) -> None:
        if not self.turns:
            raise RuntimeError("Cannot add tool message before a user turn.")
        self.turns[-1].tool_results.append(Message(role="tool", content=content))

    def as_openai_messages(self) -> List[dict[str, Any]]:
        messages: List[dict[str, Any]] = [{"role": "system", "content": self.system_prompt}]
        for turn in self.turns:
            messages.append({"role": turn.user.role, "content": turn.user.content})
            for tool_msg in turn.tool_results:
                messages.append({"role": tool_msg.role, "content": tool_msg.content})
            if turn.assistant:
                messages.append({"role": turn.assistant.role, "content": turn.assistant.content})
        return messages

