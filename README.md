# quark-h5-downloader

**免登录、无 Cookie、无会员**——直接从夸克网盘公开分享链接下载任意大小文件的 AI 技能 / 独立命令行工具。

一个 Python 文件搞定：分享链接进，文件出。

## 为什么能下载

夸克网盘的 PC 端下载接口 (`/file/download`) 对未登录游客只放行单张图片，大文件一律返回 401。但它的 **H5 预览接口** (`/share/sharepage/rich_text/preview`) 会对游客签发一个公开的 CDN 直链 (`https://dl-c-*.drive.quark.cn`)，这个直链可以下载任意大小的原始文件。

本工具走的就是这条链路：

```
分享链接 → 游客 stoken → 递归文件树 → H5 预览直链 → 流式下载
```

全程不需要账号、Cookie、会员，也不需要第三方解析服务。

## 特性

- 🔓 **零门槛**：无需登录、无需 Cookie、无需会员、无文件大小限制。
- 📁 **整站下载**：递归遍历整个分享文件夹，保留原始目录结构。
- 🎯 **灵活筛选**：按关键词或 fid 精确下载指定文件。
- 🛡️ **稳健下载**：断点续传、大小校验、失败自动重试、同名副本去重复用。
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

# 下载全部文件
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a

# 下载到指定目录
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o /path/to/out

# 按关键词下载（逗号分隔，匹配文件名）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK,教程"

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

## 技术细节

三步 API 链路、请求头要求、分页坑点、回退通道、错误码对照，详见 [`references/api_notes.md`](references/api_notes.md)。

## License

MIT
