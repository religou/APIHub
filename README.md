# APIHub

公司内部的 API 管理平台：按"系统 → 分组 → API"浏览接口，管理员上传源文档后由内嵌 AI 整理成草稿，审核后发布。

术语见 `GLOSSARY.md`，架构决定见 `docs/adr/`，需求见 GitHub issue #1。

## 部署

单个 Docker 镜像，连接外部 MySQL 8：

```
docker build -t apihub .
docker run -d -p 8000:8000 --env-file .env -v apihub-data:/data apihub
```

环境变量见 `.env.example`。首次启动时自动建表，并创建初始平台管理员。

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

后端测试连接真实 MySQL，会清空 `APIHUB_TEST_DATABASE_URL` 指向的数据库：

```
cd backend
echo "APIHUB_TEST_DATABASE_URL=mysql+pymysql://root:***@127.0.0.1:3306/apihub_test" > .env.test
uv run pytest
```

前端：`cd frontend && npm test`
