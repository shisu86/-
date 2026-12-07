"""开发用 JWT 签发脚本（模拟 Java 认证中心）。

用途：本机联调时替代 Java 侧签发 Token。AI 服务本身仍然只验签、不签发。
私钥与 Token 都写在 keys/ 下，已被 .gitignore 排除，不会进入仓库，也不用于生产。

用法：
    python scripts/dev_token.py           # 确保密钥存在，生成四种角色的 Token
    python scripts/dev_token.py --print   # 同时把 Token 打印到终端

输出文件：keys/dev_tokens.json
公钥路径：keys/dev_public.pem（写入 .env 的 jwt_public_key_path）
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Windows 终端默认 GBK，中文输出会乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parent.parent
KEYS_DIR = ROOT / "keys"
PRIVATE_KEY_PATH = KEYS_DIR / "dev_private.pem"
PUBLIC_KEY_PATH = KEYS_DIR / "dev_public.pem"
TOKENS_PATH = KEYS_DIR / "dev_tokens.json"
# 前端开发期从这里按角色取 Token；该文件已被 .gitignore 排除，生产部署前需删除
WEB_TOKENS_PATH = ROOT / "web" / "public" / "dev-tokens.json"

ISSUER = "gov-auth"
AUDIENCE = "gov-ai"
TTL_DAYS = 7

# 与前端 mock 的四种身份保持一致，便于角色切换时权限表现相同
ROLES: dict[str, dict] = {
    "clerk": {
        "sub": "u-clerk",
        "role": "clerk",
        "dept_id": "dept_A",
        "dept_scope": ["dept_A"],
        "max_level": 2,
    },
    "reviewer": {
        "sub": "u-reviewer",
        "role": "reviewer",
        "dept_id": "dept_A",
        "dept_scope": ["dept_A", "dept_B", "dept_C"],
        "max_level": 3,
    },
    "manager": {
        "sub": "u-manager",
        "role": "manager",
        "dept_id": "dept_A",
        "dept_scope": ["dept_A", "dept_B", "dept_C"],
        "max_level": 3,
    },
    "admin": {
        "sub": "u-admin",
        "role": "admin",
        "dept_id": "sys",
        "dept_scope": ["*"],
        "max_level": 4,
    },
}


def ensure_keys() -> None:
    """密钥不存在时生成一对；已存在则复用，避免已签发的 Token 失效。"""
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    if PRIVATE_KEY_PATH.exists() and PUBLIC_KEY_PATH.exists():
        return

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    PRIVATE_KEY_PATH.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    PUBLIC_KEY_PATH.write_bytes(
        key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    print(f"已生成开发密钥：{PRIVATE_KEY_PATH}")
    print(f"请确认 .env 中 jwt_public_key_path={PUBLIC_KEY_PATH}")


def sign(claims: dict) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        **claims,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(days=TTL_DAYS),
    }
    return jwt.encode(payload, PRIVATE_KEY_PATH.read_bytes(), algorithm="RS256")


def main() -> None:
    parser = argparse.ArgumentParser(description="生成开发用 JWT")
    parser.add_argument("--print", action="store_true", help="同时打印 Token")
    args = parser.parse_args()

    ensure_keys()
    tokens = {name: sign(claims) for name, claims in ROLES.items()}
    payload = json.dumps(tokens, ensure_ascii=False, indent=2)
    TOKENS_PATH.write_text(payload, encoding="utf-8")

    WEB_TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
    WEB_TOKENS_PATH.write_text(payload, encoding="utf-8")

    print(f"Token 已写入：{TOKENS_PATH}（有效期 {TTL_DAYS} 天）")
    print(f"前端开发 Token：{WEB_TOKENS_PATH}")
    if args.print:
        print(json.dumps(tokens, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
