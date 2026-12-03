# quark-h5-downloader

> **夸克下载，不用登录，下载任何文件。**

**免登录、无 Cookie、无会员、无文件大小限制**——直接从夸克网盘公开分享链接下载文件的 AI 技能 / 独立命令行工具。一个 Python 文件搞定：分享链接进，文件出。

## 核心优势

| 亮点 | 说明 |
|---|---|
| 🚀 **不用登录** | 不需要账号、Cookie、会员，拿到公开分享链接就能下 |
| 📦 **任何文件、任意大小** | 从几 KB 到几十 GB 的大文件，一样畅快下载 |
| ⚡ **下载速度快** | 实测 19.8MB 单文件 6.2 秒完整下载，走公开 CDN 高速通道 |
| 📁 **整站下载** | 递归遍历整个分享文件夹，保留原始目录结构 |
| 🎯 **灵活筛选** | 按关键词或 fid 精确下载指定文件 |
| 🛡️ **稳健可靠** | 断点续传、大小校验、智能自动重试、同名副本去重复用 |
| 🧩 **单文件** | 核心逻辑全在 `scripts/quark_dl.py` 一个文件里，可当 CLI 也可 import 当库 |
| 🎬 **视频兜底** | 自动适配视频预览通道，多格式多分辨率 |

## 高速下载实测

| 项目 | 结果 |
|---|---|
| 测试文件 | 19.8MB 大型 exe 文件 |
| 下载耗时 | **6.2 秒** 完整落盘 |
| 完整字节 | `20709376` 字节，大小校验通过 |
| 通道 | H5 预览签发公开 CDN 直链，支持 HTTP Range |
| 登录状态 | 全程游客态，零登录 |

## 简单三步

```
分享链接 → 游客 stoken → H5 直链 → 高速下载
```

安装只要一行：

```bash
pip install requests
```

Python 3.8+ 均可，无需其他依赖。

## 用法

```bash
# 列出分享文件树
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -l

# 下载全部文件（任意大小，免登录）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a

# 下载到指定目录
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o /path/to/out

# 按关键词下载（逗号分隔，匹配文件名）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK,教程"

# 按 fid 精确下载单个文件
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" --fid <文件fid> -a

# 试运行：只列将要下载的文件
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

完整接口细节见 [`references/api_notes.md`](references/api_notes.md)。

## 目录结构

```
quark-h5-downloader/
├── SKILL.md                  # 技能定义（AI 读取）
├── README.md                 # 本文件
├── scripts/
│   └── quark_dl.py           # 核心下载器（单文件，全部逻辑）
└── references/
    └── api_notes.md          # API 接口细节与最佳实践
```

## License

MIT
