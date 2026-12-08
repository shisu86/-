"""越权检索检查：确认返回结果都落在调用者的权限范围内。

用法（需先启动 API 与 Redis/索引组件）：
    .venv/Scripts/python scripts/check_permissions.py

退出码 0 表示全部通过；非 0 表示发现越权或服务不可用。
"""
import json
import sys

import httpx

API_BASE = "http://127.0.0.1:8010"

# 覆盖不同科室、不同密级的查询词，尽量让各路召回都有结果
QUERIES = ("专项资金", "差旅费", "公务接待", "越权验证")


def _load_tokens() -> dict:
    with open("keys/dev_tokens.json", encoding="utf-8") as f:
        return json.load(f)


def _search(base: str, token: str, query: str) -> list[dict]:
    response = httpx.post(
        f"{base}/v1/kb/search",
        headers={"Authorization": f"Bearer {token}"},
        json={"query": query, "top_k": 20},
        timeout=180,
    )
    response.raise_for_status()
    return response.json()["hits"]


def _assert_in_scope(role: str, hits: list[dict], scope: list[str], max_level: int) -> None:
    """命中必须满足：科室在范围内（或全局）且密级不超上限。"""
    for hit in hits:
        if "*" not in scope and hit["dept_id"] not in scope:
            raise AssertionError(
                f"{role} 越权：命中 {hit['dept_id']} 的「{hit['title']}」，"
                f"可读范围 {scope}"
            )
        if hit["security_level"] > max_level:
            raise AssertionError(
                f"{role} 越权：命中密级 {hit['security_level']} 的「{hit['title']}」，"
                f"上限 {max_level}"
            )


def main() -> int:
    tokens = _load_tokens()

    # 每个角色在 JWT 里的真实权限，与接口返回结果逐条核对
    scopes = {
        "clerk": (["dept_A"], 2),
        "reviewer": (["dept_A", "dept_B", "dept_C"], 3),
        "manager": (["dept_A", "dept_B", "dept_C"], 3),
        "admin": (["*"], 4),
    }

    try:
        for role, (scope, max_level) in scopes.items():
            token = tokens.get(role)
            if not token:
                print(f"跳过 {role}：keys/dev_tokens.json 中没有该角色")
                continue
            for query in QUERIES:
                hits = _search(API_BASE, token, query)
                _assert_in_scope(role, hits, scope, max_level)
            print(f"{role}: {len(QUERIES)} 个查询均未越权")
    except (httpx.HTTPError, AssertionError) as exc:
        print(f"检查失败：{exc}")
        return 1

    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
