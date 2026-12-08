"""格式校验接口：只给问题清单，不改原文。"""
from fastapi import APIRouter, Depends

from ..schemas.review import ReviewIssue, ReviewRequest, ReviewResponse
from ..security import UserCtx, get_current_user
from ..services import review

router = APIRouter(prefix="/v1/review", tags=["review"])


@router.post("/check", response_model=ReviewResponse)
async def check_format(
    payload: ReviewRequest,
    user: UserCtx = Depends(get_current_user),
) -> ReviewResponse:
    """硬规则校验 + 规范用语建议。所有角色可用。"""
    hard_issues, suggestions = review.check_format(payload.content)

    return ReviewResponse(
        code=0,
        hard_issues=[ReviewIssue(**issue.as_dict()) for issue in hard_issues],
        suggestions=[ReviewIssue(**issue.as_dict()) for issue in suggestions],
    )
