# BeyondPrice：桌面 / SaaS 基础设施基线（候选，尚未部署）

## 分工与第一版架构

- **桌面版**：维持本机 SQLite WAL、独立的操作日志与可选真实行情缓存；不因云部署强加 PostgreSQL/Redis。在 SQLite 中只放单进程任务与版本索引；经授权的批量历史数据用本地 Parquet/DuckDB；不要把真实账户密钥或余额并入快照、分析数据集或日志。独立备份 SQLite 与数据清单，记录清单摘要。
- **SaaS**：PostgreSQL 是组织、成员、授权、订阅状态、计量明细、持久任务、幂等、报告和证据索引的唯一事实源。事务内写任务及 outbox，同一租户内唯一约束；worker 租约/重试、去重及失败队列通过 PG，Redis 故障不能丢任务、放宽权限或增加额度。训练或研究都不自动操作账户。
- **Redis**：只做授权过滤后的可重建缓存、请求合并及节流。会话撤权与付费权益查 PG；Redis 限流不可用时走守恒限流或返回可重试错误，不能放行无限调用。Key 至少包含环境、租户/授权域、数据源、市场/场所/类型、合约、周期、复权、时点版本；不同套餐未验证可共享许可证前不复用跨租户数据。最新报价可用 10s 起点，日线 5–15min 起点，均须结合供应商限制；旧数据只能标识与提示，要区分源时点和采集时点。缓存失败降级须并发有界；不要把慢查都打向供应商。
- **对象存储**：历史 Parquet / 不可变证据包按供应商、市场、场所、品种、周期、分区日期，私有用户资料再加租户。键加入内容摘要，上传校验后在 PG 原子提交清单，读者只看已提交的 manifest ID+对象 version ID+SHA-256。字段区分 event/published/effective/received，多版本追加不覆写；失败只留下不可见待清理对象。优先版本控制、私有 Bucket、默认加密、最小 IAM、备份复原；仅在许可、删除机制和合规评审后启用 Object Lock，不锁私人资料造成无法删除。首版可验证本地文件与正式 S3 兼容存储的同一契约，不采购云。
- **访问与付费**：OIDC 登录/组织成员 → 从已验身份导出租户，拒绝客户端自报 tenant_id。PG runtime 切勿使用 bootstrap/owner/superuser/BYPASSRLS；RLS 默认拒绝，分读写 policy、ENABLE+FORCE；事务内 SET LOCAL 等价调用 set_config('app.tenant_id', <经过授权验证的租户>, true)，connection pool 使用前清理，短事务，业务层显式 tenant scope。务必避免可接收任意 SQL 的入口，不能把用户可写 GUC 当作独立身份认证；支撑层单独检验授权。独立迁移角色。所有关系复合 tenant_id 外键；报表、worker、计量/文件下载均测。支付回调验签、幂等和重放保护；付费权益与实收分开，退款/降级/撤权及时生效。租户配额由持久台账控制。支持全链路删除策略、导出与合规保留。
- **供数边界**：供应商合同单独核对授权用途、商用、再分发、地区、权限、保留时间。当前同花顺 Key 只对应行情，不是券商持仓；私有 OKX Read 永远单独校验许可，不得把桌面配置平移到 SaaS。真实账户余额绝不进共享缓存或商品数据包。

## Private infrastructure starter

docker/compose.saas.yaml 是独立验证模板，只提供无公开端口的内部 PG 与有 ACL 的 Redis。没有可公网访问的应用、TLS 网关、S3 服务或线上持久任务改造；单独的 tenant-foundation.sql 只是租户隔离基线，不会随 Compose 自动应用，不代表 SaaS 已就绪。不拉镜像，也不连接线上环境。环境需显式准备当前组织审查的本地镜像完整摘要（PostgreSQL 按模板使用 16 或 17 官方主线镜像目录语义；更新主版本先确认 PGDATA 准备）和仓外权限受限且容器服务账号可读的 secret 文件。不要在命令行、配置输出、Git、镜像、日志中写真实密钥。Redis ACL 中禁用默认用户，应用实例用户使用密码的 SHA-256 摘要（不是明文）；示意：user default off; user bp_cache on #<64位摘要> ~bp:cache:* -@all +ping +get +mget +set +del +unlink +pexpire +pttl，实际文件每用户一行，按客户端行为增权，严禁 CONFIG/FLUSH/KEYS 及任意脚本能力。不要在未授权环境启动；配置验证用 docker compose -f docker/compose.saas.yaml config --quiet，运行另需用户环境与权限。

## 上线前验收顺序

1. 无公网端口；Redis 匿名必拒、普通用户不可读异前缀或执行危险命令；PG 运行角色不做迁移，非 bootstrap。认证与 PG/RLS 层双重测试异租户名单、ID 枚举、异租户 FK、pool 重用、漏 context、对象签名与撤权、worker 任务恢复；不得露出对方资源是否存在。
2. 压测 Redis 断开、清空、满内存、供应商 429/断网；不得返回伪实时样本、串租户或重复扣额度。缓存不计入确认支付，重放支付回执与任务写入需保持一次有效。
3. PG 备份在隔离环境故障恢复，核对任务、报告、计量、清单与对象摘要；备份本身也受租户/访问加密和保留约束。设起步恢复目标建议 RPO≤15 min、RTO≤60 min，未实际演练不能宣称达到。对象版本、清单新旧引用、错误删除、重新导入和过期回收逐个演练。
4. 首个付费用例只开放确认有权的只读数据：不开放账户交易、不把本机功能误当多租户。先监测缓存命中率、供应商 429、outbox 积压、租户/套餐用量、目标恢复耗时；持续超目标后才加副本、队列拆分或 Kafka、横向分区。
5. 开发独立本机演练通过后，再提交环境容量/地区/许可/托管成本及回滚门槛，待用户确认后才部署。

参考：[PostgreSQL RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)、[Redis ACL](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/)、[Redis eviction](https://redis.io/docs/latest/develop/reference/eviction/)、[S3 版本和 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)、[MarketDB](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/python/toolkit/marketdb/README.md)、[Qlib PIT](https://qlib.readthedocs.io/en/stable/advanced/PIT.html)、[QuantDinger 持久层与任务](https://github.com/OpenByteInc/QuantDinger/blob/main/docs/architecture/PROCESS_ROLES_AND_TASKS.md)。
