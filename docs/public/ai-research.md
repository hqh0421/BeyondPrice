# 本机只读 AI 投研

打开「AI 投研」直接提问，无需先选标的。公司商业模式、行业、大盘、国际经济都能问。标的识别仅用于匹配公开证据；未匹配、存在歧义或未取得可核验数据时，继续做开放研究，不阻断发送，也不猜测标的。开放研究基于模型知识，明确标注未核验行情或外部资料，不编造实时数字或引用。明确匹配的多个标的仍可一起研究。打开页面或历史不会调用模型。所选模型只接收本次问题和可用的公开依据；账户、持仓、笔记、附件和旧会话都不会发送。不要在问题中输入账号或密钥。

公开行情、财报和其他已接入的资料通过白名单工具取得，Agent 只按本次问题和查询预算选用；不直接访问任意 URL、账户或交易。A 股供应商批次时间并非个股成交时间；同一问题中的每条证据注明所属标的、来源和时间。缺失或无权访问的数据不会冒充真实值。引用校验只确认编号对应本轮材料，不代表模型结论经过事实审核。本功能不执行交易，不提供个性化投资指令。

生成记录和对应的证据快照保存在本机 Docker 数据卷，按标的显示最近 20 条；当前每条独立生成，不自动带入旧问答。「模型配置」的验证使用和投研相同的生成接口，向选中的模型发送一条固定短消息，实际收到可用正文才算通过。验证不读取投研历史或账户资料，不生成投研记录；可能消耗少量 Token。Token 看板只记录模型实际报告的用量。

如容器的系统 DNS 给模型域名返回代理 Fake IP，可选加 `compose.model-direct.yaml`，将 `BP_MODEL_DIRECT_DNS_HOSTS` 设为逗号分隔的精确模型 API 主机名。只有匹配的 HTTPS 模型地址使用 [Google Public DNS 的 HTTPS 接口](https://developers.google.com/speed/public-dns/docs/doh/)解析 IPv4；仅发送域名，仍拒绝非公网地址并使用原域名校验证书。模型请求直接连接验证后的地址，不读取系统代理；其他域名、行情和账户不受影响。

右上「历史对话」打开右侧抽屉，可检索并打开近期已保存的研究。点回答旁的「保存复盘」可把该次问题、回答和原引用标记出来，在「已保存复盘」单独查看。左侧「日志管理」可跳到已保存复盘，也能翻阅原有本机笔记，不再提供单独的手写输入框。取消保存只移除标记，不删除历史或证据。这里的报告是独立生成的，不自动用作后续对话上下文。

输入区支持把 PNG/JPEG/WebP、PDF、UTF-8 TXT/Markdown/CSV 放进本机附件草稿，可以点回形针选取、拖入输入框，或在浏览器提供文件剪贴板内容时复制文件后粘贴。只传来文字或文件路径时，不会读取本机文件。附件最多三个、每个 2 MiB，暂存在容器内存，可移除，30 分钟后清除；本版不解析、不随问题发给模型，也不写入研究历史。@ 菜单当前只保留 MCP/技能引用，不执行工具、不读取账户。

## 本机语音输入

启用实时转写后，点击发送旁的话筒即可边说边看临时文字。停录后，[SenseVoice](https://github.com/k2-fsa/sherpa/blob/master/docs/source/onnx/sense-voice/pretrained.rst) 复核整段，再填入输入框，可编辑、不自动发送。最多录 30 秒。实时引擎不可用时仍可停录后离线转写。离开页面会停止录音；音频只在当前浏览器和同机容器内存中处理，不落盘、不记日志、不发给外部服务，也不需要投研模型密钥。

语音是可选层：用 `Dockerfile.voice` 从常规 BeyondPrice 镜像构建，提供命名构建上下文 `voice_wheels`（与 `docker/voice-requirements.lock` 对应的 Linux amd64 Python 3.12 wheels）。构建安装时不用联网。启动时加 `compose.voice.yaml`，将 `BP_VOICE_HOST_MODEL_DIR` 指向经核验的 SenseVoice 模型目录（含 `model.int8.onnx` 和 `tokens.txt`），只读挂到同一个工作台容器。普通镜像不装语音依赖；引擎不可用时不会请求麦克风权限。

实时预览再加 `compose.voice-stream.yaml`，将 `BP_VOICE_HOST_STREAM_MODEL_DIR` 指向经核验的[中英 Zipformer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20/tree/98590b7) 目录，按容器约定命名为 `encoder.int8.onnx`、`decoder.onnx`、`joiner.int8.onnx` 和 `tokens.txt`；只挂载本机只读权重，不纳入代码仓库。先核验 `/api/v1/ai-voice/status` 的 `stream_available`，再用真实录音检查停录前出现预览。
