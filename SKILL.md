---
name: quark-h5-downloader
description: 免登录、无 Cookie、无会员地从夸克网盘（pan.quark.cn）公开分享链接下载任意大小文件。当用户给出夸克分享链接并要求下载文件/文件夹、批量下载、或询问如何不登录下载夸克网盘资源时使用本技能。通过游客 stoken + H5 预览接口签发公开 CDN 直链，绕过 PC 端"游客只允许单图"和"大文件需登录"的限制。
agent_created: true
---

# Quark H5 Downloader

## Overview

从夸克网盘公开分享链接直接下载文件，**无需登录、无需 Cookie、无需会员**。核心是三步 API 链路：用分享 ID 换游客 `stoken`，递归列出分享树拿到每个文件的 `fid` + `share_fid_token`，再用 H5 预览接口换取公开 CDN 下载直链。

关键事实：夸克 PC 端 `/1/clouddrive/file/download` 接口对游客只放行单张图片、大文件返回 401（`pc web guest only allows single image`）；H5 页面游客点击下载走的 `file/share/download` 也有 10MB 硬限（`23018`，直链 `dl-guest-*`，`range_size=10485760`，只放行前 10MB）。但 H5 预览接口 `/1/clouddrive/share/sharepage/rich_text/preview` 会对游客签发 `https://dl-c-*.drive.quark.cn` 的公开文件直链，**支持 HTTP Range、可下载任意大小文件**。这是本技能能"无任何条件下载"的根本原因。

实测（2026-12-03）：19.8MB 的 exe 经 `rich_text/preview` 拿到直链，CDN 返回 `206` + `Content-Range: bytes 0-1023/20709376`，脚本 6.2 秒完整落盘 `20709376` 字节，全程游客态、零登录。主通道固定为 `rich_text/preview`，`file/share/download` 不作回退。

## When to Use

- 用户给出 `https://pan.quark.cn/s/xxxxxx` 形式的分享链接并要求下载。
- 需要下载整个分享文件夹、或按关键词筛选部分文件。
- 用户没有夸克账号 / 不想登录 / 文件大于游客单图限制。

不适用：需要提取码但用户未提供（脚本会尝试空提取码，失败则需用户提供）；私有文件（非公开分享）。

## Quick Start

核心脚本：`scripts/quark_dl.py`。仅依赖 `requests`（`pip install requests`）。

```bash
# 1. 列出分享文件树（默认行为）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -l

# 2. 下载全部文件到 ./downloads
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a

# 3. 下载全部到指定目录
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o /path/to/out

# 4. 按文件名关键词下载，多个关键词用逗号分隔
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK,教程"

# 5. 试运行：只列匹配项不下载
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK" -dry

# 6. 带提取码的分享
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx?pwd=1234" -a
```

## Workflow

执行下载任务时按以下顺序操作：

1. **确认链接**：从用户输入提取分享链接或纯 ID。若带 `?pwd=`，脚本自动解析提取码；若用户提到提取码但不在链接里，拼成 `?pwd=xxx` 再传入。
2. **先列目录**：运行 `-l`，向用户展示文件树与总体积，确认目标文件存在、命名符合预期。这是避免下错文件的必要步骤。
3. **筛选下载**：按用户需求选择 `-a`（全部）或 `-f`（关键词）。下载到用户指定目录；未指定则用 `-o` 给一个明确目录。
4. **校验结果**：脚本内置大小校验、断点续传（`.part`）、失败重试（4 次）、同名副本复用。对压缩包可再用 7-Zip `t` 命令校验 CRC。
5. **报告**：给出文件数量、总体积、保存路径。

## API 链路参考

详细的接口地址、参数、请求头、坑点与回退通道见 `references/api_notes.md`。实现原理与改造方向见 `README.md`。

### 三步核心（速查）

| 步骤 | 方法 | 端点 | 关键参数 |
|---|---|---|---|
| 1. 取 stoken | POST | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token` | `pwd_id`, `passcode` |
| 2. 列目录 | GET | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail` | `pwd_id`, `stoken`, `pdir_fid`, `share_fid_token`, `_page`, `_size` |
| 3. 取直链 | GET | `https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview` | `fid`, `fid_token`, `fr=h5`, `pr=ucpro`, `pwd_id`, `stoken` |

## Critical Notes

- **分页参数**：列目录必须用 `_page` / `_size`（下划线前缀），分页终止条件是 `metadata._count < metadata._size` 或 `_page * _size >= _total`。用错参数名（如 `page`/`size`）会导致每页固定只返回 10 条且漏掉后续目录。
- **share_fid_token**：子目录必须带父目录返回的 `share_fid_token` 才能列出内容，根目录传空。
- **请求头**：H5 预览必须带 `Referer: https://vt.quark.cn/`、`Origin: https://vt.quark.cn`、`x-clouddrive-st: null`，否则可能被拒。
- **下载直链**：下载 CDN 直链时用**独立干净会话**，只带 `User-Agent`，不要带 API 阶段的 Cookie / Origin / x-clouddrive-st，否则 CDN 可能返回 403 或 SSL 异常。
- **直链时效**：`auth_key` / `token` 有效期有限（约 6 小时），大文件下载前应现取直链；脚本已做到"取链即下"。
- **UA**：统一用标准桌面 Chrome UA（`Chrome/120.0.0.0`）。

## Resources

### scripts/
- `quark_dl.py` — 单文件、自包含下载器。既是 CLI 也可作为库 import（`QuarkShare` 类）。包含链接解析、stoken 获取、递归列树、H5 直链解析、视频预览回退、流式下载、断点续传、大小校验、重试、去重复制。无需修改即可直接运行。

### references/
- `api_notes.md` — 接口细节、请求头要求、错误码、回退通道、踩坑记录。
