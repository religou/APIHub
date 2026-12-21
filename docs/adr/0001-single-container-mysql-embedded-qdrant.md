# 单容器部署：外部 MySQL + 进程内嵌入的 Qdrant

平台以单个 Docker 容器交付，容器内包含前端静态文件和 FastAPI 后端。业务数据存放在外部 MySQL（通过环境变量配置连接），AI 问答所需的向量检索使用 Qdrant Python 客户端的本地嵌入模式，在后端进程内运行，数据持久化到挂载目录。

选择 MySQL 是团队偏好，但 MySQL 社区版没有向量索引和相似度检索，因此需要另一个向量存储。用户要求单容器、不用 Docker Compose，所以没有把 Qdrant 作为独立服务部署；在几千个 API 的规模下，嵌入模式够用。数据库不放进应用容器，避免容器重建时丢失数据。

## Considered Options

- PostgreSQL + pgvector：一个数据库同时解决业务数据和向量检索，因团队选定 MySQL 而放弃。
- MySQL 全文索引（ngram）代替向量检索：对口语化提问的召回效果较差。
- MySQL 和 Qdrant 服务都装进同一容器（supervisord）：升级、备份困难，容易丢数据。

## Consequences

嵌入模式的 Qdrant 只支持单进程访问，后端不能多副本水平扩展。若将来需要多副本，要把 Qdrant 改为独立服务部署。
