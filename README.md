# Quark Free High Speed Download

### 夸克网盘免费高速下载器

> **不用登录 · 不花一分钱 · 速度不设限 · 贴个链接直接满速下**

夸克网盘的分享链接，粘进来就能下。没有账号、没有会员、没有额度、没有限速、没有等待、没有广告。

两种形态，一个内核：**Windows 桌面 GUI**（双击即用，不装 Python）和 **命令行工具**（单文件，可 import 当库）。

---

## 它到底好在哪

| 优点 | 具体是什么 |
| :--- | :--- |
| 🆓 **完全免费** | 不要会员、不要付费、不要积分、不要试用期。开源 MIT，永久免费 |
| 🔓 **不用登录** | 不需要账号、不要扫码、不要 Cookie、不要手机号。连登录入口都不碰 |
| ⚡ **满速下载** | 直连公开 CDN，不经任何中转服务器，能跑多快就跑多快，不给你压速 |
| 🚀 **多连接分片** | 单文件也切块多连接并行拉（动态分块防拖尾），多文件再叠加并发。线程数自己调，任意值不设上限 |
| 📥 **直接下载** | 贴链接 → 预览 → 勾选 → 下载。四步到底，没有倒计时、没有跳转页 |
| 📦 **不限大小** | 几 KB 的小 txt 到几十 GB 的整季视频，一视同仁，没有大小门槛 |
| 🚫 **没有条数限制** | 一次下一个文件夹里的全部文件，不按个数卡你 |
| 📁 **整目录递归** | 多层子文件夹原样还原，目录结构一点不乱 |
| 🛡️ **断了能接着下** | 断点续传 + 大小校验 + 四次退避重试，网一抖不用从头再来 |
| 🎬 **视频不挑格式** | 主通道拿不到直链时自动切视频预览通道，多分辨率多格式兜底 |

---

## 桌面版 · 双击就用

![PLAYSONGS 界面](desktop/screenshots/main.png)

下载地址：**[Releases 页取 PLAYSONGS.exe](https://github.com/playsongs114/quark-free-high-speed-download/releases/latest)**

单文件 `14.8 MB`（`15,514,345` 字节），Python 解释器、Tk 运行时、TLS 库、CA 证书、字体全部封在 exe 内部，解压即跑。不依赖 Python、不依赖 VC++ 运行库、不依赖 .NET、不写注册表，U 盘拷到任何一台 Windows 10/11 x64 都能双击打开，删掉 exe 就是彻底卸载。

### 四步下完一个分享

```
1. 粘贴链接   →   2. 点「预览」   →   3. 勾选要的文件   →   4. 点「下载」
```

「预览」只解析目录、不拉数据，先把里面有什么摆在眼前，勾完再下。不想下的直接不勾，一个字节都不浪费。

预览出来 **默认一个都不勾**，想要的自己点，不点就不下。

任务框 **按目录聚合，不铺平**：分享根目录下有几个条目就显示几行，文件夹合成一行带 `N 个文件` 和总大小。一百个文件的图包也只占一行，不会刷满整屏。

### 目录可以点进去

每个目录行左边有个三角，**点这一行就进到这一层**（方框除外，方框只管勾选），里面的子目录继续可以点，想进多深进多深。

```
▾ 2026 旅行记录/        8 个文件      ← 点行收起
    ▸ 视频成片 4K/       2 个文件      ← 点行再进一层
    ▸ 照片原图/          3 个文件
      夏日海边 延时.mp4   765.8MB
```

- **点方框** = 勾选 / 取消这一项，勾目录就是勾它下面全部文件
- **点行上其他任何地方** = 展开 / 收起这一层（目录行整行都是热区，手型光标提示）
- 子目录自己也有勾选框，只想下某一层就勾那一层
- 目录部分勾选时显示减号，全选显示对勾，没勾是空框
- 一进预览只有根层，界面上不会出现一屏文件

### 滚动

任务框右侧有一条自绘滚动条，行数超出一屏才出现。

- 滚轮一格滑 1.6 行，带缓动收尾，不是硬跳
- 滚动条可以直接拖，也可以点轨道空白跳过去
- 列表是一个独立画布，整块平移，几百个文件也只重画视野内那几行，不卡
- 下载推进到视野外的行，视口自己软跟随，不会突然蹦一下

### 界面里有什么

| 区域 | 作用 |
| :--- | :--- |
| 链接输入框 | 粘贴任意夸克分享链接，带 `?pwd=` 提取码也行 |
| 右侧按钮 | 自动三态：`预览` → `下载` → `取消` |
| 整体进度条 | 全部选中文件的总进度 |
| 当前文件行 | `2/8  第三天 城市漫步.mp4  +5 个同时下载`，同时下的告诉你几个 |
| 速度行 | `45% · 1.6GB/3.5GB · 11.4MB/s · 剩 2分51秒 · 并发 6`，速度走 4 秒滑动窗口 |
| 保存路径行 | 显示当前目录，右侧「更改下载路径」随时换位置，配置持久保存 |
| 文件任务框 | 勾选框 + 三角展开 + 层级缩进 + 大小 + 状态 + 行内进度线，右侧自绘滚动条，滚轮带缓动 |
| 每行速度 | 正在下的每一行右侧自己带速度，`48% · 4.0MB/s`，哪条快哪条慢一眼看出来 |

### 多连接分片下载：把带宽吃满

**一条连接跑不满你的宽带，那就同时开几条。** 现在不只是多文件并发——
**单个文件也会切成许多小块，用多条连接并行拉**，这才是大文件提速的关键。

```
下载线程滑杆/数字框：1 … 128（默认）… 2048 … 8192 … 任意值，自己填，不设上限
单文件：全部连接预算用于它的分片下载
多文件：按文件大小调度（大文件优先、少开文件多给连接；全小文件多开吃延迟）
```

- **线程自己调**：界面滑杆选档位（1~8192），数字框可填任意正整数（如 16384）；同时文件数、分块大小、重试次数也能在界面改，全部持久保存、下次下载立即生效；CLI 用 `-t/--threads`、`--parallel-files`、`--chunk-mb`、`--retry`
- **并发爬坡**：先开少量连接测速，吞吐还在涨就翻倍加连接直到你设的线程数，涨不动就停在当前并发——超大线程数也不会一启动就把整机拖慢
- **动态分块+尾部窃取**：文件切成约线程数 8 倍的块动态领取；队列空了还有慢块时，空闲连接窃取慢块剩余部分并行拉，慢连接拖不住整段
- **断点续传**：`.part.json` 位图记录已完成块；改线程数/分块大小后旧进度按字节折算保留；块内断连从已下字节续拉，不整块重下
- **直链过期自动刷新**：下载中直链失效（401/403）自动换新直链续下；服务器限流（429）按 Retry-After 退避，不把限流打成失败
- **连接复用+目录缓存**：全局共享连接池跨文件复用；大分享目录树缓存 10 分钟，重复下载跳过全树解析；已知 fid 可 `--fid/--fid-token` 直达
- 服务端不支持 Range 时自动回退单流；大小校验、副本复用、每行速度照旧
- 速度说明：最终速度受你的宽带和夸克 CDN 节点限速影响，引擎只负责把可用带宽吃满。实测夸克真实文件 128 线程约 2.8MB/s、16 线程约 2.2MB/s（测试机出口约 2.3MiB/s 已吃满）；一般推荐 32~256 线程，填更大也行，爬坡会自动停在跑满的并发
- 本地限速基准（每连接 3MiB/s，24MiB）：单连接 3.0MiB/s → 32 连接约 46MiB/s；高带宽场景（每连接 20MiB/s，128MiB）：单连接 20 → 64 连接约 157MiB/s（测试机 CPU 上限）；复现：`python tests/benchmark_download.py`

### 键盘与交互

| 操作 | 效果 |
| :--- | :--- |
| `Enter` | 等同于点右侧按钮 |
| `Esc` | 关闭窗口 |
| `Ctrl+V` | 粘贴链接 |
| 点目录行（方框以外） | 展开 / 收起这一层，整行都是热区 |
| 点勾选框 | 勾选 / 取消（目录 = 整棵子树） |
| 点「全选」 | 全选 / 全不选 |
| 滚轮 / 拖滚动条 | 翻列表，滚轮带缓动，拖条即时跟手 |
| 点状态行 | 下载完成后直达输出目录 |
| 点 `WeChat:ReLyfe1136` | 复制微信号到剪贴板 |
| 点「点个星星吧!」 | 打开本项目主页 |
| 右上 `—` | 最小化到任务栏 |
| 拖标题区 | 移动窗口 |

### 源码自己跑

```bash
pip install requests
python desktop/playsongs_dl.py
```

需要 Python 3.8+ 和 Tk（Windows 官方安装包自带）。

### 自己打包 exe

```bash
cd desktop
pip install pillow pyinstaller
pyinstaller --noconfirm --clean --onefile --noconsole ^
  --name PLAYSONGS --icon app.ico ^
  --add-data "IAmMusic.ttf;." ^
  --paths "..\scripts" ^
  --hidden-import quark_dl --hidden-import requests ^
  --hidden-import urllib3 --hidden-import charset_normalizer ^
  playsongs_dl.py
```

产物在 `dist/PLAYSONGS.exe`。

也可以不自己打包：仓库的 GitHub Actions（`.github/workflows/build-exe.yml`）
会在每次推送/PR 时先跑引擎测试，再用 Windows 机器自动打包 exe 并上传
artifact；打 `v*` 标签时自动发布到 Releases。

---

## 命令行版 · 单文件内核

核心逻辑在 `scripts/quark_dl.py`（接口/CLI）+ `scripts/download_engine.py`（多连接分片引擎），零第三方依赖（除 `requests`）。

```bash
pip install requests
```

```bash
# 列出分享里有什么
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -l

# 全部下载（免登录、不限速、不限大小）
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a

# 下到指定目录
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o /path/to/out

# 只下名字里带关键词的
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "教程,SK"

# 精确下某一个文件
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" --fid <文件fid> -a

# 先看看会下哪些，不动手
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK" -dry

# 带提取码
python scripts/quark_dl.py "https://pan.quark.cn/s/xxxxxx?pwd=1234" -a
```

### 全部参数

| 参数 | 说明 |
| :--- | :--- |
| `url` | 分享链接或纯分享 ID（必填） |
| `-a, --all` | 下载全部文件 |
| `-l, --list` | 仅列出文件树，不下载 |
| `-f, --filter` | 按文件名关键词下载，逗号分隔 |
| `--fid` | 按文件 fid 下载，可重复指定 |
| `-o, --output` | 输出目录，默认 `./downloads` |
| `--root-fid` | 起始目录 fid，默认 `0`（根目录） |
| `--root-token` | 起始目录 share_fid_token |
| `--base` | 输出路径前缀 |
| `-dry, --dry` | 试运行，只列将要下载的文件 |
| `-t, --threads` | 下载连接数（总预算），任意正整数不设上限，默认 128，如 `-t 2048` |
| `--parallel-files` | 同时下载文件数，`0`=自动（默认） |
| `--chunk-mb` | 分块大小 MiB，`0`=自动（默认） |
| `--retry` | 单块重试次数，默认 6 |
| `--fid-token/--size/--name` | 与 `--fid` 配合直达下载，跳过全树解析 |
| `--no-cache` | 不用目录树缓存，强制重新解析 |
| `--no-resume` | 禁用断点续传 |
| `-q, --quiet` | 静默模式 |

### 当库用

```python
from quark_dl import QuarkShare

qs = QuarkShare("https://pan.quark.cn/s/xxxxxx")
qs.get_stoken()                        # 拿游客 stoken，不用登录
files = qs.tree()                      # 递归列出全部文件
for f in files:
    if not f["is_dir"]:
        url = qs.get_direct_url(f["fid"], f["tok"])
        if url:
            qs.download(url, f["path"], f["size"])
```

---

## 当 AI 技能用

把整个仓库目录放进 `~/.workbuddy/skills/`（用户级）或项目的 `.workbuddy/skills/`（项目级）。AI 读到 `SKILL.md` 后，遇到夸克分享下载任务会自动按 `scripts/quark_dl.py` 的工作流执行。

---

## 它是怎么做到的

三步接口，全程游客身份，不碰任何账号体系。

| 步骤 | 方法 | 端点 | 关键参数 |
| :--- | :--- | :--- | :--- |
| 1. 取 stoken | POST | `drive-pc.quark.cn/1/clouddrive/share/sharepage/token` | `pwd_id`, `passcode` |
| 2. 列目录 | GET | `drive-pc.quark.cn/1/clouddrive/share/sharepage/detail` | `pwd_id`, `stoken`, `pdir_fid`, `share_fid_token`, `_page`, `_size` |
| 3. 取直链 | GET | `drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview` | `fid`, `fid_token`, `fr=h5`, `pr=ucpro`, `pwd_id`, `stoken` |

拿到的是夸克自己的公开 CDN 地址，下载请求直接打到 CDN，中间没有任何第三方中转。速度上限只取决于你的带宽和 CDN 节点质量。

第 3 步走不通时，自动切 `video/preview` 通道，换三组 `base / fr / site` 参数重试，覆盖视频类文件。

---

## 目录结构

```
quark-free-high-speed-download/
├── desktop/                  # Windows 桌面版源码
│   ├── playsongs_dl.py       # GUI 主程序（Tk，自绘无边框窗口）
│   ├── make_icon3.py         # 应用图标生成器（改 stroke_for 调笔画粗细）
│   ├── make_shot.py          # README 界面图生成
│   ├── test_tree.py          # 目录树 / 勾选逻辑自检
│   ├── app.ico               # 图标，10 档尺寸 16~256
│   ├── IAmMusic.ttf          # 标题字体
│   ├── Champignon.otf        # 图标字体
│   └── screenshots/          # 界面截图
├── scripts/
│   ├── quark_dl.py           # 接口 + CLI（可当库 import）
│   └── download_engine.py    # 多连接分片下载引擎
├── tests/                    # 引擎实测 / 速度基准 / GUI 线程控件自检
├── .github/workflows/        # CI：跑测试 + Windows 自动打包 exe
├── SKILL.md                  # AI 技能定义
├── README.md                 # 本文件
└── LICENSE                   # MIT
```

---

## 环境要求

| 形态 | 要求 |
| :--- | :--- |
| 桌面 exe | **一个文件就是一切**。Windows 10/11 x64 双击就跑：不用装 Python、不用装任何运行时、不用 VC++ 运行库、不装 .NET、不写注册表、不建服务。拷到 U 盘换台机器照样跑 |
| 桌面源码 | Python 3.8+ 带 Tk，`pip install requests` |
| 命令行 | Python 3.8+，`pip install requests` |

exe 里的解释器、Tk、字体、依赖库全部打进去了，断网也能启动（下载当然要联网）。想删就是删掉那个 exe，不留任何残留。

---

## 常见问题

**会限速吗？**
不会。请求直接打到夸克公开 CDN，本项目不设任何速度上限，也不做流量中转。

**文件大小有上限吗？**
没有。走的是 HTTP Range 分块流式写入，几十 GB 的文件一样下，内存占用恒定。

**为什么不用登录？**
夸克分享页对游客签发 `stoken`，H5 预览接口凭这个 token 就能拿到公开 CDN 直链。整个链路不需要账号身份。

**下到一半断了怎么办？**
重新点下载。已下载的部分保留为 `.part` 文件，会用 `Range: bytes=<已有长度>-` 续上，不会从头再来。

**同名文件会重复下吗？**
不会。已存在且大小一致直接跳过；同一个分享里内容相同的文件会走本地副本复制，秒出。

**多个文件是排队下吗？单文件能多线程吗？**
都不排队。单文件切块多连接并行拉，多文件按大小调度同时下。线程数在界面滑杆/数字框自己调（任意值，不设上限），CLI 用 `-t 2048` 这样指定。

---

## 免责声明

本项目仅用于下载**公开分享**的夸克网盘链接，不涉及账号登录、不破解任何权限、不绕过会员体系。请只下载你有权获取的内容，并遵守所在地区的法律法规与夸克网盘的服务条款。使用本工具产生的后果由使用者自行承担。

---

## License

MIT © playsongs114

**觉得好用就点个 ⭐ Star，这是唯一的要求。**
