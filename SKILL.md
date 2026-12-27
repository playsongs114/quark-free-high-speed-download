---
name: quark-free-high-speed-download
description: 免登录、无 Cookie、无会员、高速地从夸克网盘（pan.quark.cn）公开分享链接下载任意大小文件。当用户给出夸克分享链接并要求下载文件/文件夹、批量下载、或询问如何不登录下载夸克网盘资源时使用本技能。通过游客 stoken + H5 预览接口签发公开 CDN 直链，支持任意大小文件的高速下载。
agent_created: true
---

# Quark Free High Speed Download

## Overview

从夸克网盘公开分享链接直接下载文件，**无需登录、无需 Cookie、无需会员**。核心是三步 API 链路：用分享 ID 换游客 `stoken`，递归列出分享树拿到每个文件的 `fid` + `share_fid_token`，再用 H5 预览接口换取公开 CDN 下载直链。

关键事实：H5 预览接口 `/1/clouddrive/share/sharepage/rich_text/preview` 对游客签发 `https://dl-c-*.drive.quark.cn` 的公开文件直链，**支持 HTTP Range、可下载任意大小文件，下载速度快**。这是本技能能"免登录、任意大小、高速下载"的根本原因。

## When to Use

- 用户给出 `https://pan.quark.cn/s/xxxxxx` 形式的分享链接并要求下载。
- 需要下载整个分享文件夹、或按关键词筛选部分文件。
- 用户想要免登录、高速下载任意大小文件。

带提取码的分享：把 `?pwd=xxxx` 拼进链接即可，脚本自动解析。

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

# 7. 指定下载连接数（任意正整数，不设上限，默认 128）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -t 2048
```

## Workflow

执行下载任务时按以下顺序操作：

1. **确认链接**：从用户输入提取分享链接或纯 ID。若带 `?pwd=`，脚本自动解析提取码；若用户提到提取码但不在链接里，拼成 `?pwd=xxx` 再传入。
2. **先列目录**：运行 `-l`，向用户展示文件树与总体积，确认目标文件存在、命名符合预期。这是避免下错文件的必要步骤。
3. **筛选下载**：按用户需求选择 `-a`（全部）或 `-f`（关键词）。下载到用户指定目录；未指定则用 `-o` 给一个明确目录。
4. **校验结果**：脚本内置大小校验、断点续传（`.part`+位图）、单块重试（默认 6 次）、直链过期自动刷新、同名副本复用。对压缩包可再用 7-Zip `t` 命令校验 CRC。
5. **报告**：给出文件数量、总体积、保存路径。

## API 链路参考

实现原理与改造方向见 `README.md`。

### 三步核心（速查）

| 步骤 | 方法 | 端点 | 关键参数 |
|---|---|---|---|
| 1. 取 stoken | POST | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token` | `pwd_id`, `passcode` |
| 2. 列目录 | GET | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail` | `pwd_id`, `stoken`, `pdir_fid`, `share_fid_token`, `_page`, `_size` |
| 3. 取直链 | GET | `https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview` | `fid`, `fid_token`, `fr=h5`, `pr=ucpro`, `pwd_id`, `stoken` |

## 最佳实践

- **分页参数**：列目录统一用 `_page` / `_size`（下划线前缀），完整遍历每一页，终止条件为 `metadata._count < metadata._size` 或 `_page * _size >= _total`。
- **share_fid_token**：子目录带上父目录返回的 `share_fid_token` 即可列出内容，根目录传空。
- **请求头**：H5 预览带 `Referer: https://vt.quark.cn/`、`Origin: https://vt.quark.cn`、`x-clouddrive-st: null`，稳定签发直链。
- **下载直链**：共享连接池下载 CDN 直链，只带 `User-Agent`，跨文件复用连接省握手。
- **多连接分片**：`scripts/download_engine.py` 把单文件切块多连接并行拉（动态分块、尾部窃取、并发爬坡、续传位图、块内续拉、429 退避），`-t/--threads` 调连接数（任意值不设上限，默认 128，推荐 32~256）；多文件按大小调度、大文件优先，取直链并行。目录树缓存 10 分钟，已知 fid 用 `--fid/--fid-token` 直达跳过全树解析。
- **边解析边下载**：CLI 默认开启，文件一发现就进优先队列开下（大分享省整段解析等待），`--no-stream` 回退先解析完再下；`-dry` 始终先列全。GUI 预览边解析边显示，解析中可勾选下载。
- **慢连接自动换**：引擎实时监测每条连接吞吐，持续明显慢于中位数的自动换新连接续拉；掉速自动补连接（不超过用户线程数）。`--no-slow-kick` 可关自动换。
- **直链时效**：`auth_key` / `token` 有效期约 6 小时，脚本"取链即下"，大文件始终用最新直链。
- **UA**：统一用标准桌面 Chrome UA（`Chrome/120.0.0.0`）。

## Resources

### scripts/
- `quark_dl.py` — CLI + 库（`QuarkShare` 类）：链接解析、stoken、并行递归列树（`walk/tree(on_entry=...)` 边解析边回调）、边解析边下载、H5 直链解析（并行取链+缓存）、视频预览回退、去重复制。
- `download_engine.py` — 多连接分片下载引擎：动态分块、尾部窃取、并发爬坡、慢连接自动换、掉速补连接、共享连接池、断点续传位图（改线程不清零）、块内续拉、直链刷新、429 退避、Range 不支持时回退单流；线程数任意正整数。
