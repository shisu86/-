# 政务内部公文辅助与知识库智能体

内网部署的「带权限的 RAG + 人在环」公文 Copilot。AI 微服务基于 Python/FastAPI，与既有 Java 业务系统对接。

需求与设计见 [docs/](docs/README.md)，项目规则见 [CLAUDE.md](CLAUDE.md)。

## 当前进度

- M1/M2：需求与设计文档定稿（docs/01–13）
- M3 阶段 A：基础设施已完成（脚手架、配置、DB、JWT 验签、审计、健康检查、DDL）
- M3 阶段 B1：上传入库（docx 解析、切片、写库）、PG 关键词检索、文档详情与切片接口
- M3 阶段 B2：Celery 队列划分、上传改异步建任务、Worker 解析入库、任务状态查询与重试/死信
- M3 阶段 B3：解析支持 docx / pdf / xlsx，扫描页 OCR（PaddleOCR 可选依赖），切片保留页码
- M3 阶段 B4：切片批量向量化（BGE-M3，1024 维），向量写入索引 outbox，支持本地模型与 vLLM 接口
- M3 阶段 B6：outbox 消费、Milvus/ES 双索引写入、回填索引 ID、全部就绪才置 indexed
- M3 阶段 C：权限感知检索（向量 + BM25 + RRF 融合，权限过滤下推，PG 降级与冷却）
- M3 阶段 D：知识问答 SSE 流式接口，引用编号、心跳保活、断线取消、审计留痕
- M3 阶段 F/G/H：格式校验、PDF 导出（水印 + 审计）、文档下线/恢复/重建、任务重试、配置管理、审计查询
- M3 阶段 B7：定时对账（索引缺失自动重建、到期 outbox 重投、死信告警）
- M3 阶段 E（骨架）：起草 SSE、人工确认、修改差异、request_id 幂等；LangGraph checkpoint 在兼容环境启用
- M3 阶段 H 收尾：按用户限流（10 次/分钟，Redis 固定窗口）与写操作幂等（Redis + `idempotency` 表）
- 前端：Vue 3 + Vite + TS（`web/`），上传、检索、详情、问答、校验、管理类页面已接真实接口，起草页仍为 mock
- 下一阶段：接入真实 LLM 联调问答与起草；与 Java 网关联调 JWT/组织树；上线演练

## 开发环境

- Python 3.12
- Docker（PostgreSQL 15 + Redis 7，独立开发实例，端口 5433/6380）

## 快速启动

```bash
# 1. 依赖组件（不占用现有容器的端口）
#    只做上传/解析时可先不启动 milvus 与 elasticsearch；
#    Milvus 依赖 etcd + MinIO，首次启动较慢
docker compose -f deploy/docker-compose.dev.yml up -d
# 内存紧张时可以先只起基础组件
# docker compose -f deploy/docker-compose.dev.yml up -d postgres redis

# 2. 虚拟环境
#    扫描件 OCR 追加 ocr：.[dev,ocr]；本地向量化追加 local：.[dev,local]
py -3.12 -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

# 3. 初始化数据库（可重复执行）
docker exec -i govdoc-pg psql -U govdoc -d govdoc < sql/001_init.sql

# 4. 启动服务（本机 8000 被占用，示例用 8010）
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# 5. 另开终端启动 Worker（Windows 开发环境用 solo 池）
#    解析、向量化、索引分三个队列，可以分开启动，开发机也可以一个进程同时消费
.venv/Scripts/python -m celery -A app.celery_app worker -Q ingest.parse -c 1 -l info --pool=solo
.venv/Scripts/python -m celery -A app.celery_app worker -Q ingest.embed -c 1 -l info --pool=solo
.venv/Scripts/python -m celery -A app.celery_app worker -Q ingest.index -c 1 -l info --pool=solo

# 6. 定时对账（可选）：单独启动 beat 与 maintenance Worker
.venv/Scripts/python -m celery -A app.celery_app beat -l info
.venv/Scripts/python -m celery -A app.celery_app worker -Q maintenance -c 1 -l info --pool=solo
```

> 对账每 10 分钟执行一次：修复「已索引但缺索引 ID」的文档、重投到期的 outbox，
> 并把死信数量写入告警日志。间隔由 `RECONCILE_INTERVAL_SECONDS` 配置。

> Elasticsearch 使用 `deploy/elasticsearch/Dockerfile` 构建的镜像，已内置 IK 中文分词
> （`ES_ANALYZER=ik_max_word`）。若换成不带 IK 的官方镜像，索引创建会失败，
> 需要把 `ES_ANALYZER` 改回 `standard`；切换分词器后用
> `python scripts/reindex_es.py --recreate` 全量重建索引。

> 向量化默认用本地 BGE-M3（`EMBEDDING_PROVIDER=local`），模型目录由
> `EMBEDDING_MODEL_PATH` 指定，例如 `D:/vibecoding/models/bge-m3`。
> 生产环境可改为 `http`，通过 `EMBEDDING_BASE_URL` 调用内网 vLLM 的
> OpenAI 兼容接口。向量写入 `index_outbox`，等 B6 同步到 Milvus。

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

检索走「Milvus 向量召回 + ES 关键词召回 → RRF 融合」，权限条件下推到两个索引；
任一路不可用会降级为 PG 关键词检索，响应里 `degraded=true`。越权检查：

```bash
.venv/Scripts/python scripts/check_permissions.py
```

检索接口示例（Token 取自 `keys/dev_tokens.json`）：

```bash
curl -X POST http://127.0.0.1:8010/v1/kb/search \
  -H "Authorization: Bearer <clerk-token>" \
  -H "Content-Type: application/json" \
  -d '{"query":"专项资金"}'
```

知识问答（SSE，需要配置 `LLM_BASE_URL`）：

```bash
curl -N -X POST http://127.0.0.1:8010/v1/qa/stream \
  -H "Authorization: Bearer <clerk-token>" \
  -H "Content-Type: application/json" \
  -d '{"query":"专项资金怎么使用"}'
```

格式校验（所有角色）：

```bash
curl -X POST http://127.0.0.1:8010/v1/review/check \
  -H "Authorization: Bearer <clerk-token>" \
  -H "Content-Type: application/json" \
  -d '{"content":"市财政局关于规范管理的通知\n……","doc_type":"通知"}'
```

管理与审计接口（`/v1/export`、`/v1/admin/config`、`/v1/audit`、文档下线/恢复/重建、任务重试）
的权限与字段见 `docs/05-接口契约.md` 与 `docs/11-接口设计.md`。

开发期没有内网 LLM 时，可用固定回复的假服务联调问答与起草：

```bash
.venv/Scripts/python -m uvicorn scripts.dev_llm:app --port 8001
# .env 中设置 LLM_BASE_URL=http://127.0.0.1:8001/v1
```

起草接口（SSE：sources → token → interrupt，然后调用确认接口）：

```bash
curl -N -X POST http://127.0.0.1:8010/v1/draft/stream \
  -H "Authorization: Bearer <clerk-token>" \
  -H "Content-Type: application/json" \
  -d '{"request_id":"draft-1","points":"起草一份关于开展专项资金检查的通知"}'
```

任务状态查询：

```bash
curl http://127.0.0.1:8010/v1/kb/tasks/<task_id> \
  -H "Authorization: Bearer <clerk-token>"
```

## 内网部署

```bash
# 1. 构建前端静态文件
cd web && npm run build && cd ..

# 2. 准备环境变量（JWT 公钥、LLM 地址、模型目录等）
cp .env.example .env

# 3. 构建并启动全部服务（API、三类 Worker、Beat、Nginx、依赖组件）
docker compose -f deploy/docker-compose.prod.yml up -d --build
```

入口为 `http://<host>:8080`，前端静态资源由 Nginx 托管，接口统一走 `/ai/` 前缀；
SSE 已在 `deploy/nginx.conf` 中关闭缓冲。生产环境请启用 HTTPS 并替换
`EMBEDDING_PROVIDER=http` 指向内网 vLLM。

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
