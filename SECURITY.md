# Security Policy

**English** | [简体中文](#安全政策)

## Reporting a vulnerability

If the repository's GitHub **Security → Report a vulnerability** private reporting feature is available, use it. If it is unavailable, open a public issue only asking for a private reporting channel. Do not include vulnerability details, reproduction steps, affected private systems or credentials in that public issue.

In a private report, include the affected version or commit, impact, expected and actual behavior, and minimal reproduction steps using synthetic data. Do not test third-party or production systems without explicit authorization. Share only the information necessary to reproduce the issue. Please coordinate disclosure privately while the issue is investigated.

## Scope and versions

Reports about authorization for read-only account and market-data access, credential vault, model and notification requests, isolation of research data, evidence integrity, and request or resource bounds are welcome. Report the precise affected version or commit; this policy makes no promise of a fixed response time, guaranteed patch release or long-term support window.

## Deployment and secret hygiene

Keep the default local service private; use separate, least-privileged read-only account credentials. Review authorization, transmitted data and provider terms before enabling external models, data or notifications. Avoid sending real investment/account data in reports.

This project is for research and decision support, not personalized investment advice or brokerage order execution.

See also [Contributing](CONTRIBUTING.md) and [Code of Conduct](CODE_OF_CONDUCT.md).

---

# 安全政策

[English](#security-policy) | **简体中文**

## 漏洞报告

如果仓库的 GitHub **Security → Report a vulnerability** 私密漏洞报告功能可用，请通过该功能报告。如果尚未启用，可提交公开 Issue **仅询问私密联系渠道**，不得在公开 Issue 中附带漏洞详情、复现步骤、受影响的私有系统或凭据。

私密报告请说明受影响版本或提交、影响、预期与实际行为，以及使用合成数据的最小复现步骤。未经明确授权不得测试第三方或生产系统，只分享复现所需的最少信息。调查过程中请协调私密披露。

## 范围与版本

欢迎报告只读账户与行情权限、凭据保险库、模型及通知请求、投研数据隔离、证据完整性、请求及资源边界方面的安全问题。请标明准确受影响版本或提交；本政策不承诺固定响应时限、补丁发布时间或长期支持周期。

## 部署与凭据安全

保持默认本地服务私有；使用独立、最小权限的只读账户凭据。启用外部模型、数据或通知前核对授权、发送范围与供应商条款。报告不得附带真实投资及账户数据。

本项目用于研究与决策支持，不提供个性化投资建议或券商交易委托执行。

另见[贡献指南](CONTRIBUTING.md)和[行为准则](CODE_OF_CONDUCT.md)。
