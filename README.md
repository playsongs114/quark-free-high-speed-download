# quark-h5-downloader

> **夸克下载，不用登录，下载任何文件。**

**免登录、无 Cookie、无会员、无文件大小限制**——直接从夸克网盘公开分享链接下载文件的 AI 技能 / 独立命令行工具。一个 Python 文件搞定：分享链接进，文件出。

## 核心承诺

| 你以为的限制 | 实际情况 |
|---|---|
| 大文件要登录 | ❌ 游客直链支持任意大小，实测 19.8MB 单文件 6 秒下完 |
| 只有会员能下 | ❌ 不需要账号、Cookie、会员 |
| 游客只能下小图 / 10MB | ❌ 那是 `file/share/download` 的限制；本工具走 `rich_text/preview`，无此限制 |
| 要第三方解析站 | ❌ 全自实现，不依赖任何外部解析服务 |

**唯一前提**：文件来自公开分享链接（`https://pan.quark.cn/s/xxxxxx`）。若分享带提取码，用 `?pwd=xxxx` 传入即可。

## 为什么能下载任何文件

夸克网盘的 PC 下载接口 `/1/clouddrive/file/download` 对未登录游客只放行单张图片，大文件返回 401；游客下载接口 `file/share/download` 也有 **10MB 硬限**（`23018 download file size limit`，直链域名 `dl-guest-*`，仅放行前 10MB）。

但它的 **H5 预览接口** `/1/clouddrive/share/sharepage/rich_text/preview` 会对游客签发一个公开 CDN 直链 `https://dl-c-*.drive.quark.cn`，该直链 **可下载任意大小的原始文件，且支持 HTTP Range 断点续传**。

本工具走的就是这条链路：

```
分享链接 → 游客 stoken → 递归文件树 → H5 预览直链 → 流式下载（任意大小）
```

全程不需要账号、Cookie、会员，也不需要第三方解析服务。

## 实测验证（2026-12-03）

| 项目 | 结果 |
|---|---|
| 测试分享 | `33cefae25074`（标题「LV端游」） |
| 目标文件 | `LV全功能管理员运行.exe` · `cc9d74ba993043bfad62f0bff071aca3` |
| 文件大小 | `20709376` 字节（19.8MB） |
| 直链接口 | `rich_text/preview` → `dl-c-sz-u.drive.quark.cn` |
| CDN 响应 | `206 Partial Content`，`Content-Range: bytes 0-1023/20709376` |
| 下载结果 | ✅ 完整落盘 `20709376` 字节，耗时 6.2 秒，全程游客态 |
| 对比：`file/share/download` | ❌ `23018`，`range_size=10485760`（10MB 上限） |

结论：**`rich_text/preview` 通道不存在 10MB 限制，游客可下载任意大小文件。**

## 特性

- 🔓 **零门槛**：无需登录、无需 Cookie、无需会员、**无文件大小限制**。
- 📁 **整站下载**：递归遍历整个分享文件夹，保留原始目录结构。
- 🎯 **灵活筛选**：按关键词或 fid 精确下载指定文件。
- 🛡️ **稳健下载**：断点续传（HTTP Range）、大小校验、失败自动重试、同名副本去重复用。
- 📦 **单文件**：核心逻辑全在 `scripts/quark_dl.py` 一个文件里，可当 CLI 也可 import 当库。
- 🎬 **视频兜底**：普通预览失败时自动尝试视频预览通道。

## 安装

```bash
pip install requests
```

无需其他依赖，Python 3.8+ 均可。

## 用法

```bash
# 列出分享文件树（不给下载参数时的默认行为）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -l

# 下载全部文件（任意大小，免登录）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a

# 下载到指定目录
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o /path/to/out

# 按关键词下载（逗号分隔，匹配文件名）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK,教程"

# 按 fid 精确下载单个大文件
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" --fid cc9d74ba993043bfad62f0bff071aca3 -a

# 试运行：只列将要下载的文件，不实际下载
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK" -dry

# 带提取码的分享
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx?pwd=1234" -a
```

### 全部参数

| 参数 | 说明 |
|---|---|
| `url` | 分享链接或纯分享 ID（必填） |
| `-a, --all` | 下载全部文件 |
| `-l, --list` | 仅列出文件树 |
| `-f, --filter` | 按文件名关键词下载，逗号分隔 |
| `--fid` | 按文件 fid 下载，可重复指定 |
| `-o, --output` | 输出目录，默认 `./downloads` |
| `--root-fid` | 起始目录 fid，默认 `0`（根目录） |
| `--root-token` | 起始目录 share_fid_token |
| `--base` | 输出路径前缀 |
| `-dry, --dry` | 试运行，不实际下载 |
| `--no-resume` | 禁用断点续传 |
| `-q, --quiet` | 静默模式 |

### 作为库使用

```python
from quark_dl import QuarkShare

qs = QuarkShare("https://pan.quark.cn/s/xxxxxx")
qs.get_stoken()
files = qs.tree()                      # 列出全部文件
for f in files:
    if not f["is_dir"]:
        url = qs.get_direct_url(f["fid"], f["tok"])
        if url:
            qs.download(url, f["path"], f["size"])
```

## 作为 AI 技能使用

把整个 `quark-h5-downloader/` 目录放到 `~/.workbuddy/skills/`（用户级）或项目的 `.workbuddy/skills/`（项目级）。AI 读到 `SKILL.md` 后，遇到夸克分享下载任务会自动按 `scripts/quark_dl.py` 的工作流执行。

## 接口链路速查

| 步骤 | 方法 | 端点 | 关键参数 |
|---|---|---|---|
| 1. 取 stoken | POST | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token` | `pwd_id`, `passcode` |
| 2. 列目录 | GET | `https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail` | `pwd_id`, `stoken`, `pdir_fid`, `share_fid_token`, `_page`, `_size` |
| 3. 取直链 | GET | `https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview` | `fid`, `fid_token`, `fr=h5`, `pr=ucpro`, `pwd_id`, `stoken` |

关键坑点：`detail` 分页必须用 `_page`/`_size`（下划线前缀），子目录必须带父级返回的 `share_fid_token`；`rich_text/preview` 需带 `Referer/Origin: https://vt.quark.cn` 与 `x-clouddrive-st: null`；下载 CDN 直链用独立干净会话（仅 UA），避免 403。

完整细节见 [`references/api_notes.md`](references/api_notes.md)。

## 目录结构

```
quark-h5-downloader/
├── SKILL.md                  # 技能定义（AI 读取）
├── README.md                 # 本文件
├── scripts/
│   └── quark_dl.py           # 核心下载器（单文件，全部逻辑）
└── references/
    └── api_notes.md          # API 接口细节、请求头、错误码、踩坑记录
```

## License

MIT
