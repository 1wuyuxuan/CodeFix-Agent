# CodeFix-Agent

**基于大语言模型的 Python 代码仓库分析与自动修复平台**

CodeFix-Agent 面向 Python 代码仓库，围绕代码接入、静态结构分析、Bug 诊断、补丁生成、人工审核和自动化验证，提供一套可追踪的代码问题诊断与修复流程。

## 项目亮点

- **代码仓库分析**：接入本地代码仓库，扫描 Python 文件并通过 AST 提取函数、类和调用点。
- **跨文件依赖分析**：解析函数调用关系，识别跨文件调用并生成仓库依赖关系图。
- **LLM 辅助诊断**：结合用户提交的问题描述和检索到的代码上下文，调用 DeepSeek 模型生成诊断结果。
- **补丁生成与校验**：根据诊断结果生成 Unified Diff，并检查补丁目标路径和差异文件头等信息。
- **人工审核与安全应用**：补丁应用前需要人工批准；批准后应用补丁并运行自动化测试。
- **执行记录与回滚**：记录诊断、补丁、测试输出和任务状态；测试失败时支持回滚处理。

## 系统界面

<table>
  <tr>
    <td width="50%" align="center">
      <strong>工作台</strong><br />
      <img src="docs/screenshots/dashboard.png" alt="CodeFix-Agent 工作台" width="100%" />
    </td>
    <td width="50%" align="center">
      <strong>仓库管理</strong><br />
      <img src="docs/screenshots/repository-management.png" alt="代码仓库管理页面" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <strong>依赖分析</strong><br />
      <img src="docs/screenshots/dependency-analysis.png" alt="代码依赖关系图" width="100%" />
    </td>
    <td width="50%" align="center">
      <strong>Bug 智能诊断</strong><br />
      <img src="docs/screenshots/diagnosis-results.png" alt="Bug 智能诊断结果" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <strong>补丁人工审核</strong><br />
      <img src="docs/screenshots/patch-review.png" alt="补丁人工审核页面" width="100%" />
    </td>
    <td width="50%" align="center">
      <strong>修复历史与测试结果</strong><br />
      <img src="docs/screenshots/repair-history.png" alt="修复历史和自动化测试结果" width="100%" />
    </td>
  </tr>
</table>

## 核心业务流程


系统围绕 Python 代码仓库的自动修复展开，依次完成仓库接入、扫描与索引、AST 解析与依赖分析、Bug 诊断、补丁生成与校验、人工审核、补丁应用及自动化测试。测试通过后记录修复结果，测试失败时执行回滚并保存记录。

## 技术栈

| 模块 | 技术 |
| --- | --- |
| 后端框架 | Python、FastAPI |
| 数据库 | PostgreSQL |
| ORM 与迁移 | SQLAlchemy 2.x、Alembic |
| 数据库驱动 | psycopg 3 |
| 代码解析 | Python AST |
| 大模型接入 | OpenAI 兼容 SDK、DeepSeek API |
| 后端测试 | pytest、httpx |
| 前端框架 | Vue 3、TypeScript |
| 前端构建 | Vite |
| 路由与请求 | Vue Router、Axios |
| 依赖图可视化 | Cytoscape.js |
| 容器服务 | Docker Compose |

## 项目结构

```text
CodeFix-Agent/
├── app/
│   ├── api/routes/          # 仓库、索引、依赖分析、诊断与修复接口
│   ├── crud/                # 数据库 CRUD 操作
│   ├── db/                  # 数据库连接与会话
│   ├── models/              # SQLAlchemy 数据模型
│   ├── schemas/             # Pydantic 数据结构
│   └── services/            # 扫描、解析、诊断、补丁与修复服务
├── alembic/                 # 数据库迁移
├── frontend/
│   └── src/
│       ├── api/             # 前端 API 封装
│       ├── layouts/         # 页面布局
│       ├── router/          # 路由配置
│       ├── types/           # TypeScript 类型
│       └── views/           # 工作台、仓库、依赖、诊断、修复页面
├── tests/                   # 后端自动化测试
├── docs/screenshots/        # README 页面截图
├── .env.example             # 环境变量模板
├── alembic.ini
├── docker-compose.yml
├── requirements.txt
└── app/main.py              # FastAPI 应用入口
```

## 环境要求

- Python 3.10 或更高版本
- Node.js 与 npm
- PostgreSQL 16，或可运行 Docker Compose 的环境
- Git
- DeepSeek API Key

## 本地运行

以下命令以 Windows PowerShell 为例。首次运行前，请先配置数据库和大模型 API Key。

### 1. 获取项目并配置环境变量

```powershell
git clone -b feature/dependency-analysis-accuracy https://github.com/1wuyuxuan/CodeFix-Agent.git
cd CodeFix-Agent
Copy-Item .env.example .env
```

编辑 `.env`，填写自己的配置：

```dotenv
# DeepSeek API
DEEPSEEK_API_KEY=填写自己的_API_Key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
LLM_TIMEOUT_SECONDS=60
LLM_MAX_RETRIES=2

# PostgreSQL
POSTGRES_DB=codefix_agent
POSTGRES_USER=postgres
POSTGRES_PASSWORD=设置自己的数据库密码
```

数据库连接默认使用 `127.0.0.1:5432`。如需修改主机或端口，可设置 `POSTGRES_HOST` 和 `POSTGRES_PORT`。

### 2. 启动 PostgreSQL

项目的 Docker Compose 配置包含 PostgreSQL 和 Redis。当前后端数据库会话使用 PostgreSQL，运行核心功能时可先启动 PostgreSQL：

```powershell
docker compose up -d postgres
docker compose ps
```

也可以使用本机已安装的 PostgreSQL，并确保数据库和 `.env` 配置一致。

### 3. 安装并启动后端

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

后端服务启动后可访问：

- API 根路径：`http://127.0.0.1:8000/`
- 健康检查：`http://127.0.0.1:8000/health`
- Swagger API 文档：`http://127.0.0.1:8000/docs`

### 4. 安装并启动前端

打开新的终端，在项目根目录执行：

```powershell
cd frontend
npm ci
npm run dev
```

前端开发服务器默认使用 Vite。项目已配置 `/api` 代理，开发环境下会将请求转发到 `http://127.0.0.1:8000`。

### 5. 前端生产构建

在 `frontend` 目录执行：

```powershell
npm run build
```

构建产物默认输出到 `frontend/dist/`。

## 测试

### 后端测试

在项目根目录并激活 Python 虚拟环境后执行：

```powershell
pytest -q
```

### 前端类型检查与生产构建

在 `frontend` 目录执行：

```powershell
npm run build
```

## 验证记录

截至 2026-11-30，已有验证记录如下。历史记录不代表每次查看 README 时都会重新执行测试。

| 验证项目 | 结果 | 日期 |
| --- | --- | --- |
| 后端 pytest | 408 passed，2 skipped | 2026-11-28 |
| 前端 TypeScript 检查与 Vite 构建 | 构建成功 | 2026-11-30 |
| DeepSeek API 连接 | 已完成真实 API 连通性验证 | 2026-11-15 |
| 核心端到端修复流程 | 实际操作验证成功 | 2026-11-30 |

## 配置与安全说明

- 请在本地 `.env` 中填写 API Key 和数据库密码。
- 不要将真实密钥、密码或 `.env` 文件提交到 Git。
- 仓库已通过 `.gitignore` 忽略 `.env`，并保留 `.env.example` 作为配置模板。
- 当前代码分析功能面向 Python 仓库；其他语言的语法解析能力不在本项目当前范围内。

---

**CodeFix-Agent** · AI-powered Python Repository Diagnosis and Repair
