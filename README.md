# 政务内部公文辅助与知识库智能体

内网部署的「带权限的 RAG + 人在环」公文 Copilot。AI 微服务基于 Python/FastAPI，与既有 Java 业务系统对接。

需求与设计见 [docs/](docs/README.md)，项目规则见 [CLAUDE.md](CLAUDE.md)。

## 当前进度

- M1/M2：需求与设计文档定稿（docs/01–13）
- M3 阶段 A：基础设施已完成（脚手架、配置、DB、JWT 验签、审计、健康检查、DDL）
- M3 阶段 B1：上传入库（docx 解析、切片、写库）、PG 关键词检索、文档详情与切片接口
- M3 阶段 B2：Celery 队列划分、上传改异步建任务、Worker 解析入库、任务状态查询与重试/死信
- M3 阶段 B3：解析支持 docx / pdf / xlsx，扫描页 OCR（PaddleOCR 可选依赖），切片保留页码
- 前端：Vue 3 + Vite + TS（`web/`），上传、检索、详情已接真实接口，其余页面仍为 mock
- 下一阶段：B4 向量化、B6 Milvus/ES 双索引

## 开发环境

- Python 3.12
- Docker（PostgreSQL 15 + Redis 7，独立开发实例，端口 5433/6380）

## 快速启动

```bash
# 1. 依赖组件（不占用现有容器的端口）
docker compose -f deploy/docker-compose.dev.yml up -d

# 2. 虚拟环境（需要扫描件 OCR 时追加 ocr：.[dev,ocr]）
py -3.12 -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

# 3. 初始化数据库（可重复执行）
docker exec -i govdoc-pg psql -U govdoc -d govdoc < sql/001_init.sql

# 4. 启动服务（本机 8000 被占用，示例用 8010）
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# 5. 另开终端启动入库 Worker（Windows 开发环境用 solo 池）
.venv/Scripts/python -m celery -A app.celery_app worker -Q ingest.parse -c 1 -l info --pool=solo
```

> 上传接口只建任务并立即返回，解析由 Worker 异步完成；进度用
> `GET /v1/kb/tasks/{task_id}` 查询。未启动 Worker 时任务会停在 `pending`。
>
> 解析支持 docx / pdf / xlsx。文字版 PDF 直接抽取文字层；扫描页会渲染后
> 走 OCR。OCR 是可选能力，需要 `pip install -e ".[ocr]"`，内网无外网时
> 通过 `OCR_MODEL_DIR` 指向离线模型目录。未安装 OCR 时文字版文件不受影响，
> 整份扫描件会在任务里明确失败（转 `dead`），不会无限重试。

### 开发用 JWT

AI 服务只验签、不签发。本机联调先用脚本模拟 Java 认证中心：

```bash
.venv/Scripts/python scripts/dev_token.py
```

会生成 `keys/dev_public.pem`、`keys/dev_tokens.json` 和 `web/public/dev-tokens.json`。
把 `.env` 中的 `JWT_PUBLIC_KEY_PATH` 指向 `keys/dev_public.pem`。
上述密钥与 Token 均在 `.gitignore` 中，不会入仓，也不用于生产。

### 前端

```bash
cd web
npm install
npm run dev        # http://127.0.0.1:5173
npm run build      # 产物在 web/dist，可由内网静态服务器托管
```

上传、文档列表、检索、详情已接真实接口，其余页面仍使用 mock 数据；数据访问集中在 `web/src/api/index.ts`。

## 验证

```bash
curl http://127.0.0.1:8010/healthz
curl http://127.0.0.1:8010/readyz
.venv/Scripts/python -m pytest -q
```

检索接口示例（Token 取自 `keys/dev_tokens.json`）：

```bash
curl -X POST http://127.0.0.1:8010/v1/kb/search \
  -H "Authorization: Bearer <clerk-token>" \
  -H "Content-Type: application/json" \
  -d '{"query":"专项资金"}'
```

任务状态查询：

```bash
curl http://127.0.0.1:8010/v1/kb/tasks/<task_id> \
  -H "Authorization: Bearer <clerk-token>"
```

## 配置

复制 `.env.example` 为 `.env` 按需修改。JWT 公钥由 Java 认证中心提供，放在 `keys/`，不入库、不入仓。

## 目录

```
app/       服务源码
web/       前端（Vue 3 + Vite + TS，当前 mock 数据）
sql/       数据库初始化与迁移
tests/     单元 / 集成 / 端到端
deploy/    Dockerfile、compose、Nginx
docs/      需求与设计文档
prototype/ 交互原型
```
