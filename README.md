# CodeFix-Agent

> 基于大语言模型的代码仓库分析与自动修复平台

CodeFix-Agent 面向 Python
代码仓库，提供仓库管理、代码索引、静态依赖分析、Bug
智能诊断、代码补丁生成、人工审核、补丁应用和自动化测试等能力。项目采用
Vue 3 前端、FastAPI 后端和 PostgreSQL 数据库。

## 1. 核心功能

### 仓库管理与代码索引

-   登记和管理代码仓库，保存仓库名称、本地路径、Git
    地址和默认分支等信息。
-   扫描仓库中的 Python 文件，并通过 Python AST 解析代码。
-   提取函数、类和调用点，分析函数调用关系、跨文件依赖及依赖图。
-   记录解析成功、失败和跳过等统计信息，保留解析错误详情。

### Bug 智能诊断

-   接收用户提交的 Bug 描述。
-   结合仓库代码和相关上下文构建诊断提示。
-   调用配置的 DeepSeek 模型生成诊断结果和原因分析。

### AI 智能修复

-   根据诊断信息和代码上下文生成代码补丁。
-   检查补丁目标路径和 Unified Diff 文件头。
-   在应用前验证补丁是否可以安全应用。
-   支持补丁人工审核、批准和拒绝。
-   批准后应用补丁，并通过 pytest 执行自动化测试。
-   记录修复状态和错误信息，并支持反向补丁回滚。

## 2. 系统架构

``` mermaid
flowchart TB
    U[用户] --> FE[Vue 3 前端]
    FE --> AX[Axios]
    AX --> VP[Vite /api 代理]
    VP --> API[FastAPI]
    API --> SVC[业务服务层]
    SVC --> DB[(PostgreSQL)]
    SVC --> REPO[本地代码仓库]
    SVC --> LLM[DeepSeek API]
    SVC --> IDX[扫描、索引与 AST 分析]
    SVC --> DIA[Bug 诊断与上下文构建]
    SVC --> FIX[补丁生成与校验]
    FIX --> REVIEW[人工审核]
    REVIEW --> APPLY[补丁应用]
    APPLY --> TEST[自动化测试]
    TEST --> RB[失败处理与回滚]
```

### 核心业务流程

1.  在仓库管理页面登记代码仓库。
2.  执行仓库索引，扫描并解析代码文件。
3.  在依赖分析页面查看仓库依赖关系。
4.  提交 Bug 描述，获取 AI 诊断结果。
5.  创建或启动修复任务，生成代码补丁。
6.  查看诊断和补丁，并提交人工审核。
7.  人工批准后应用补丁，执行自动化测试。
8.  根据执行结果记录修复状态，必要时执行回滚。

## 3. 技术栈

  模块             技术
  ---------------- -------------------------------
  后端             Python、FastAPI
  数据库           PostgreSQL
  ORM              SQLAlchemy 2.x
  数据库迁移       Alembic
  数据库驱动       psycopg 3
  代码解析         Python AST
  大模型接口       OpenAI 兼容 SDK、DeepSeek API
  后端测试         pytest、httpx
  前端             Vue 3、TypeScript
  构建工具         Vite
  路由             Vue Router
  HTTP 请求        Axios
  依赖关系可视化   Cytoscape.js
  容器服务         Docker Compose

## 4. 项目目录

``` text
CodeFix-Agent/
├── app/
│   ├── api/routes/              # API 路由
│   ├── crud/                    # 数据库 CRUD 操作
│   ├── db/                      # 数据库连接与会话
│   ├── models/                  # SQLAlchemy 数据模型
│   ├── schemas/                 # Pydantic 数据结构
│   └── services/                # 核心业务服务
│       ├── scanner.py
│       ├── parser.py
│       ├── indexer.py
│       ├── dependency_analyzer.py
│       ├── diagnosis.py
│       ├── problem_retriever.py
│       ├── prompt_builder.py
│       ├── repair_generator.py
│       ├── repair_service.py
│       ├── repair_workflow.py
│       ├── patch_validator.py
│       ├── patch_applier.py
│       └── test_runner.py
├── alembic/
│   └── versions/                # 数据库迁移脚本
├── frontend/
│   ├── src/
│   │   ├── api/                 # 前端 API 封装
│   │   ├── layouts/             # 页面布局
│   │   ├── router/              # 路由配置
│   │   ├── types/               # TypeScript 类型
│   │   └── views/               # 页面视图
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts
├── tests/                       # 后端自动化测试
├── .env.example
├── alembic.ini
├── docker-compose.yml
├── requirements.txt
└── app/main.py                  # FastAPI 应用入口
```

前端主要页面： - `Dashboard.vue`：工作台 -
`RepositoryManagement.vue`：仓库管理 -
`DependencyAnalysis.vue`：依赖分析 - `Diagnosis.vue`：Bug 智能诊断 -
`RepairManagement.vue`：AI 智能修复

## 5. 环境要求

-   Python 3.10 或更高版本
-   Node.js 和 npm
-   PostgreSQL 16，或 Docker
-   Git
-   DeepSeek API Key

Docker Compose 文件定义了 PostgreSQL 和 Redis
服务。当前已确认的数据库会话配置直接连接 PostgreSQL；Redis
是否为具体业务流程所必需，应以实际启用的功能为准。

## 6. 环境变量配置

在项目根目录复制环境变量模板：

``` powershell
Copy-Item .env.example .env
```

编辑 `.env`，填写自己的配置：

``` dotenv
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

# 可选，未配置时使用代码中的默认值
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
```

数据库连接使用 `postgresql+psycopg`。程序从项目根目录加载 `.env`，并检查
`POSTGRES_DB`、`POSTGRES_USER` 和 `POSTGRES_PASSWORD` 是否存在。

请勿将真实 API Key、数据库密码或 `.env` 文件提交到 Git。项目
`.gitignore` 已忽略 `.env`，并保留 `.env.example` 作为配置模板。

## 7. 启动 PostgreSQL

使用 Docker 启动 PostgreSQL：

``` powershell
docker compose up -d postgres
docker compose ps
```

也可以使用本机安装的
PostgreSQL。无论采用哪种方式，都需要确保数据库连接信息与 `.env` 一致。

## 8. 启动后端

在项目根目录执行：

``` powershell
# 创建虚拟环境
python -m venv .venv

# 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 安装依赖
pip install -r requirements.txt
```

配置数据库并启动 PostgreSQL 后，执行数据库迁移：

``` powershell
alembic upgrade head
```

启动 FastAPI：

``` powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

服务地址：

-   API 根路径：`http://127.0.0.1:8000/`
-   健康检查：`http://127.0.0.1:8000/health`
-   Swagger API 文档：`http://127.0.0.1:8000/docs`

## 9. 启动前端

打开新的终端：

``` powershell
cd frontend
npm ci
npm run dev
```

Vite 已配置 `/api` 代理，默认将请求转发到
`http://127.0.0.1:8000`。开发时需要同时运行后端和前端。

### 前端生产构建

在 `frontend` 目录执行：

``` powershell
npm run build
```

构建产物默认生成在 `frontend/dist/` 目录。

## 10. 数据库迁移命令

查看当前迁移版本：

``` powershell
alembic current
```

查看迁移历史：

``` powershell
alembic history
```

应用全部迁移：

``` powershell
alembic upgrade head
```

项目现有迁移包括初始数据表、修复记录目标文件字段、源码哈希字段和回滚状态字段。

## 11. 页面说明

  页面           主要用途
  -------------- ----------------------------------------
  工作台         系统工作区入口
  仓库管理       登记、查看和管理代码仓库，执行索引
  依赖分析       查看代码结构、函数调用和仓库依赖关系
  Bug 智能诊断   提交 Bug 描述并查看 AI 诊断结果
  AI 智能修复    管理修复任务、修复记录、补丁审核和应用

## 12. 测试与验证

### 后端测试

在项目根目录并激活虚拟环境后执行：

``` powershell
pytest -q
```

### 前端构建检查

在 `frontend` 目录执行：

``` powershell
npm run build
```

### 已有验证记录

截至 2026-11-30，项目已有以下验证记录：

  验证项目                               结果                        时间
  -------------------------------------- --------------------------- ------------
  后端 pytest 测试                       408 passed，2 skipped       2026-11-28
  前端 TypeScript 检查与 Vite 生产构建   构建成功                    2026-11-30
  DeepSeek API 连接                      已完成真实 API 连通性验证   2026-11-15

以上为已有记录，不代表编写本文档时重新执行了全部测试。代码变更后，应重新运行对应测试。

## 13. 关键实现说明

### 代码解析保护

针对深层嵌套表达式、复杂注解和异常源码，相关解析与类型推断逻辑加入了深度保护，并对部分解析异常进行捕获和统计。

### 补丁安全检查

补丁应用前会检查目标路径和 Unified Diff
文件头，并通过补丁验证模块检查补丁能否应用。正式应用和反向回滚使用 Git
Apply。执行过程设置超时时间；对于超时后无法确认的执行结果，会标记为未知，要求进一步检查。

### 人工审核

修复补丁支持人工审核。人工批准后才执行补丁应用；人工拒绝时记录拒绝原因，便于追踪修复过程。

## 14. 后续改进方向

-   进一步完善复杂 Python 语法和跨文件依赖分析。
-   提升诊断结果和补丁生成的准确性。
-   优化大规模代码仓库的索引性能。
-   增强修复过程的日志、状态追踪和异常恢复能力。
-   完善前端交互体验和部署方式。

------------------------------------------------------------------------

**CodeFix-Agent**\
AI-powered Repository Bug Diagnosis and Repair Platform
