# APIHub

公司内部的 API 管理平台：按"系统 → 分组 → API"浏览接口，管理员上传源文档后由内嵌 AI 整理成草稿，审核后发布。

术语见 `GLOSSARY.md`，架构决定见 `docs/adr/`，需求见 GitHub issue #1。

## 功能

- 浏览：系统 → 分组 → API 目录树、API 详情、修订历史、关键词搜索
- 导出：单个 API、分组或系统导出为 OpenAPI 3.0（JSON/YAML）或 Markdown
- 上传源文档：OpenAPI 3.x、Swagger 2.0、Postman Collection v2.1 由程序解析；
  Word、带文字层的 PDF、Markdown 由 AI 提取
- AI 整理：分组、补全描述和示例（带 AI 生成标记）、不指定系统时判断归属
- 审核：草稿与已发布内容逐字段对比、修改后通过、批量通过、驳回需填写理由
- 废弃提示：上传系统的完整文档后，提示文档里缺少的已发布 API
- AI 问答：基于已发布的 API 回答问题，并附上 API 链接
- 角色：平台管理员、系统负责人、查看者

## 部署

单个 Docker 镜像，连接外部 MySQL 8（ADR 0001）：

```
docker build -t apihub .
docker run -d -p 8000:8000 --env-file .env -v apihub-data:/data apihub
```

环境变量见 `.env.example`。首次启动时自动建表，并创建初始平台管理员。

`/data` 挂载卷里保存源文档原件（`documents/`）和向量索引（`qdrant/`）。向量库以嵌入模式运行在后端进程里，
所以只能运行一个容器实例。

部署后由平台管理员在“模型配置”页面配置对话模型和向量化模型（兼容 OpenAI 接口）。
没有配置时，结构化规范仍可上传和审核，只是没有 AI 分组、补全和问答。更换向量化模型后，在同一页面点“重建向量索引”。

## 本地开发

后端（Python 3.12，使用 uv）：

```
cd backend
cp ../.env.example .env   # 按本机 MySQL 修改
uv run python -m apihub
```

前端：

```
cd frontend
npm install
npm run dev               # 开发服务器把 /api 代理到 127.0.0.1:8000
```

## 测试

后端测试连接真实 MySQL。每次运行会新建一个以 `APIHUB_TEST_DATABASE_URL` 中库名加进程号命名的数据库，结束后删除。
大模型用 `tests/fake_llm.py` 中的假实现，向量库用 Qdrant 内存模式。

```
cd backend
echo "APIHUB_TEST_DATABASE_URL=mysql+pymysql://root:***@127.0.0.1:3306/apihub_test" > .env.test
uv run pytest
uv run ruff check src tests
uv run mypy
```

非结构化文档的样例文件由 `tests/fixtures/make_fixtures.py` 生成。

前端：`cd frontend && npm test && npm run build`
