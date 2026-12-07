# 政务内部公文辅助与知识库智能体

内网部署的「带权限的 RAG + 人在环」公文 Copilot。AI 微服务基于 Python/FastAPI，与既有 Java 业务系统对接。

需求与设计见 [docs/](docs/README.md)，项目规则见 [CLAUDE.md](CLAUDE.md)。

## 当前进度

- M1/M2：需求与设计文档定稿（docs/01–13）
- M3 阶段 A：基础设施已完成（脚手架、配置、DB、JWT 验签、审计、健康检查、DDL）
- 前端：按 `prototype/index.html` 完成 Vue 3 + Vite + TS 工程化（`web/`，当前使用 mock 数据）
- 下一阶段：B 知识入库

## 开发环境

- Python 3.12
- Docker（PostgreSQL 15 + Redis 7，独立开发实例，端口 5433/6380）

## 快速启动

```bash
# 1. 依赖组件（不占用现有容器的端口）
docker compose -f deploy/docker-compose.dev.yml up -d

# 2. 虚拟环境
py -3.12 -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

# 3. 初始化数据库（可重复执行）
docker exec -i govdoc-pg psql -U govdoc -d govdoc < sql/001_init.sql

# 4. 启动服务（本机 8000 被占用，示例用 8010）
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

### 前端

```bash
cd web
npm install
npm run dev        # http://127.0.0.1:5173
npm run build      # 产物在 web/dist，可由内网静态服务器托管
```

前端当前全部使用 mock 数据，数据访问集中在 `web/src/api/index.ts`；后端业务接口就绪后只替换该文件实现。

## 验证

```bash
curl http://127.0.0.1:8010/healthz
curl http://127.0.0.1:8010/readyz
.venv/Scripts/python -m pytest -q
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
