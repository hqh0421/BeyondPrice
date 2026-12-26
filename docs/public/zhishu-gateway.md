# Local Zhishu gateway integration / 本地智枢网关接入

Choose the Zhishu preset in Model Settings, enter a downstream `zsk_` key and the exact permitted model ID. Saving and testing fetch the authenticated model directory only; no inference is sent. The management token and provider secret must never be entered into BeyondPrice.

在模型配置中选择「接入智枢」，填写智枢签发的下游 Key 与真实授权模型 ID。保存及验证只读取模型目录，不推理、不消耗推理 Token。不得填写管理员令牌或供应商密钥。

- Local-only canonical URL: `http://127.0.0.1:18887/v1`. For containers, this URL is an explicit preset, mapped only to an isolated Docker bridge with a fixed private address. Configure `ZHISHU_BP_LINK_GATEWAY_IP` and `ZHISHU_BP_LINK_CLIENT_IP`; apply the provided two compose overlays to the two existing services. Do not attach the database, expose the gateway publicly or allow generic private endpoints. The target DNS must resolve exactly to the pinned address.
- The catalog advertises verified streaming and output/context capabilities when available. Old gateways remain explicitly non-streaming with a legacy 4096 output cap. The caller additionally applies its own bounded research-mode budget; context and output length are distinct.
- Streaming forwards genuine SSE; non-streaming completes once with real reported usage. Interrupted, already-recorded or unsettled calls are not silently retried. No private portfolio data is sent by this integration.
- 本地端口、独立内部网络及固定 IP 是显式部署配置；不允许通用内网模型端点。模型上下文及输出能力以已验证目录为准，研究模式自身仍有限额。断流、幂等冲突或待对账不自动重发，避免二次收费。

## Acceptance

`python scripts/verify-zhishu-gateway.py` (isolated synthetic loopback), `python scripts/verify-zhishu-gateway-ui.py` (desktop/narrow viewport), and the normal full regression. These do not prove provider availability or production throughput. The actual user's first live inference is intentionally separate.
