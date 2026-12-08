"""按用户限流：Redis 计数 + 固定窗口。

口径（docs/11 5.4）：按用户、10 次/分钟，超限返回 429 ERR_RATE_LIMITED。

为什么用「固定窗口」而不是滑动窗口：
- 固定窗口只需要 INCR + EXPIRE 两条命令，Redis 压力最小；
- 代价是窗口交界处（前一分钟末尾 + 后一分钟开头）可能放过最多 2 倍请求，
  政务服务内网流量小，这个误差可以接受。真要严格，后续换 ZSET 滑动窗口。

失败策略 fail-open：
限流是保护手段，不是业务前提。Redis 抖动或未初始化时放行并记警告，
不能因为计数组件故障让所有业务接口都不可用；真正的权限与审计不依赖这里。
"""
import logging
import time

from fastapi import Depends

from .. import redis_client
from ..errors import AppError
from ..security import UserCtx, get_current_user

logger = logging.getLogger("app.rate_limit")

# 固定窗口长度（秒），与 docs/11「10 次/分钟」的口径一致
WINDOW_SECONDS = 60


async def check_rate_limit(user: UserCtx, action: str) -> None:
    """对「用户 + 动作 + 当前窗口」计数，超过上限抛 429。

    action 是接口分组名（upload/search/qa/draft/confirm/export/review），
    不同动作各自计数，避免问答复用掉检索的额度。
    """
    from ..settings import settings  # 延迟导入，测试里便于替换配置

    if not settings.rate_limit_enabled:
        return

    client = redis_client.get_redis()
    if client is None:
        logger.warning("Redis 未就绪，跳过限流: action=%s", action)
        return

    # 固定窗口：当前时间戳整除窗口长度，整分钟轮换
    window = int(time.time()) // WINDOW_SECONDS
    key = f"rl:{action}:{user.user_id}:{window}"

    try:
        count = await client.incr(key)
        if count == 1:
            # 首次计数时设置过期，否则窗口过去后 key 会永久堆积
            await client.expire(key, WINDOW_SECONDS)
    except Exception as exc:
        # 计数失败按放行处理，不影响业务；只记警告便于发现 Redis 异常
        logger.warning("限流计数失败，按放行处理: %s", exc)
        return

    if count > settings.rate_limit_per_minute:
        raise AppError(429, "ERR_RATE_LIMITED", "操作过于频繁，请稍后再试")


def rate_limited(action: str):
    """FastAPI 依赖工厂。

    用法：``_rl=Depends(rate_limited("search"))``。
    get_current_user 在 FastAPI 里按依赖缓存，同一请求内不会重复验签。
    """

    async def _dep(user: UserCtx = Depends(get_current_user)) -> None:
        await check_rate_limit(user, action)

    return _dep
