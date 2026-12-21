# 部署资源与实测

**测试基线：**2026-12-21，运行镜像 `8ce5515`，Docker 布局 `8251815`。Windows Docker Desktop，Linux/amd64 容器，Docker VM 可见 16 个逻辑 CPU、15.62 GiB RAM。以下不是最低配置或生产容量承诺。

## 磁盘占用

| 内容 | 实测 | 口径 |
| --- | ---: | --- |
| 基础工作台镜像 | 45.63 MiB | Docker `image inspect .Size` |
| 带语音依赖的完整镜像 | **81.57 MiB** | 比基础镜像多 35.94 MiB；不含权重 |
| SenseVoice 批量模型 | 228.45 MiB | 权重与词表的文件字节数 |
| Zipformer 流式模型 | 189.83 MiB | encoder、decoder、joiner 与词表 |
| 两套语音模型合计 | 418.29 MiB | 只读挂载，不打进镜像 |
| 语音镜像 + 双模型 | **499.85 MiB** | 三项相加，不等于 Docker Desktop 实际磁盘占用 |
| 离线 wheels | 31.93 MiB | 仅构建需要；不在运行时另行挂载 |
| 当前 8765 数据卷 / 日志卷 | 约 0.21 / 0.16 MiB | 当次逻辑大小；随研究历史和使用增长 |
| 当前 8765 容器可写层 | 40 KiB | 不含数据卷；容器根文件系统只读 |

Docker 共享层、解包、构建缓存、Docker VM 磁盘和备份另计。保留旧镜像便于回滚；不要为了释放空间清除业务卷或凭据卷。

## CPU、内存与网络

基础版和带语音但未执行识别的容器，`docker stats` 单次样本分别约 **22.76 / 25.27 MiB**，均为 5 个 PID（计入线程）。容器没有独立内存或 CPU 配额，设有 128 PID 上限；15.62 GiB 是 VM 内存，不是应用用量。

在断网隔离容器中用同一条公开 **5.592 秒**、16 kHz 单声道中文样本，每条语音路径各跑两次。流式按 250 ms 切片连续送入，不等待真实播放：

| 场景 | 整容器峰值内存 | 每次 CPU 时间 | 每次处理墙钟 |
| --- | ---: | ---: | ---: |
| SenseVoice 一次性转写 | 358.3 MiB | 1.69–1.75 秒 | 2.37–2.44 秒 |
| Zipformer 流式转写 | 311.2 MiB | 2.40–2.49 秒 | 3.03–3.10 秒 |
| 两套均挂载，交替调用 | 358.1 MiB | 1.52–2.32 秒 | 2.22–2.84 秒 |

峰值读取 cgroup v2 `memory.peak`，包含计入容器的页缓存与识别子进程；CPU 为服务进程加识别子进程的 CPU 时间。墙钟包含加载和识别，不是麦克风到首字的延迟。未测并发、长录音、冷盘、低配机器或 ARM。两种识别器均在 CPU 运行，各默认 2 线程，无需 GPU。基础工作台无额外数据库服务；行情和外部投研模型按配置联网，外部费用不计入本页。离线语音不调用外部模型。

## 部署预留（建议，不是最低配置）

| 用途 | CPU | 给应用留的可用内存 | 空余磁盘 |
| --- | --- | --- | --- |
| 本机基础版 | 2 个可用逻辑核 | 512 MiB | 1 GiB 起 |
| 本机双语音版 | 2 个可用逻辑核 | 1 GiB；还跑其他重任务时从 2 GiB 评估 | 3 GiB 起 |

操作系统、Docker Desktop/WSL 本身、浏览器和别的容器另计。长期保留历史、备份或保有多版镜像时，再按实测增长扩容。[SaaS 基础设施模板](saas-infra.md)独立于工作台，PostgreSQL / Redis 配置上限为 1 GiB / 256 MiB，这不是生产容量测试。

## 复核方法

```console
docker image inspect beyondprice-workspace:latest --format "{{.Os}}/{{.Architecture}} {{.Size}}"
docker stats --no-stream beyondprice-workspace-1
docker inspect --size --format "{{.SizeRw}}" beyondprice-workspace-1
docker exec beyondprice-workspace-1 du -sb /var/lib/beyondprice /var/log/beyondprice
```

自定义 Compose 项目时换成实际容器名。复测语音用隔离容器和公开样例，不在用户实例压测。更新基础镜像、模型或语音依赖时，按[部署手册](docker-deployment.md)重建并复测本页。
