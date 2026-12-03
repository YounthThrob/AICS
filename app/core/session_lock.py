"""v2.0 会话级并发互斥锁 (change-04)。

防止同一 conversation_id 并发发消息（如双击发送、网络重试）导致 LangGraph Checkpointer 状态竞态。
采用快速失败语义：锁已被占用时立即抛 ConversationBusyError，不堆积请求。
"""
import asyncio
from contextlib import asynccontextmanager


class ConversationBusyError(Exception):
    """同一会话已有请求正在处理中。"""


_active_conversations: set[int] = set()
_guard = asyncio.Lock()


@asynccontextmanager
async def acquire_conversation_lock(conversation_id: int):
    """获取会话级非阻塞互斥锁；已占用则立即抛 ConversationBusyError。"""
    async with _guard:
        if conversation_id in _active_conversations:
            raise ConversationBusyError(f"会话 {conversation_id} 正在处理上一条消息，请稍候")
        _active_conversations.add(conversation_id)
    try:
        yield
    finally:
        async with _guard:
            _active_conversations.discard(conversation_id)


def reset_locks() -> None:
    """仅供单测清理状态。"""
    _active_conversations.clear()
