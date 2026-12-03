# 夸克网盘免登录下载 — API 技术笔记

## 背景与可行性

夸克网盘分享页对游客（未登录）的下载有多种限制，但并非全封死：

| 接口 | 游客行为 | 结论 |
|---|---|---|
| `POST /1/clouddrive/share/sharepage/token` | 正常返回 `stoken` | 可用，无需登录 |
| `GET /1/clouddrive/share/sharepage/detail` | 正常返回文件列表 | 可用，无需登录 |
| `POST /1/clouddrive/file/download` | 401 `pc web guest only allows single image` | 不可用（大文件） |
| `GET /1/clouddrive/share/sharepage/rich_text/preview` | 返回 `data.download_url`（`dl-c-*.drive.quark.cn`） | **可用，核心通道** |
| `GET /1/clouddrive/share/sharepage/video/preview` | 返回视频多分辨率地址 | 视频回退通道 |

结论：`rich_text/preview` 是游客可用的直链签发接口，对普通文件（exe/zip/rar/pdf 等）同样有效，返回公开 CDN 文件地址。

### ⚠️ 关键踩坑：`file/share/download` 有 10MB 硬限，别走错接口

H5 页面游客点击下载走的 `POST /1/clouddrive/file/share/download` 有两个硬性限制：

- 未登录态对大文件返回 `401 account null`；带游客 cookie 后变成 `23018 download file size limit`。
- 直链域名是 `dl-guest-sz-u.drive.quark.cn`，响应带 `range_size: 10485760`（10MB），**只放行文件前 10MB**。

实测：`cc9d74ba993043bfad62f0bff071aca3`（19.8MB exe）走 `file/share/download` 必然 23018；换 `rich_text/preview` 后签发 `dl-c-*.drive.quark.cn` 直链，CDN 返回 `206 Partial Content` + `Content-Range: bytes 0-1023/20709376`，**完整文件可下，无 10MB 限制**。

因此本工具主通道固定为 `rich_text/preview`，`file/share/download` 不作为回退。

## 统一请求头

API 阶段（token / detail / preview）：

```
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36
Accept: application/json, text/plain, */*
Referer: https://pan.quark.cn/            (token/detail)
Referer: https://vt.quark.cn/            (rich_text preview)
Origin:  https://vt.quark.cn/            (rich_text preview)
x-clouddrive-st: null
```

下载 CDN 直链阶段（**必须干净会话**）：

```
User-Agent: Mozilla/5.0 (...) Chrome/120.0.0.0 Safari/537.36
Accept: */*
```

不要带 API 阶段的 Cookie / Origin / x-clouddrive-st，否则 CDN 可能返回 403 或 SSL 异常。

## 接口 1：获取 stoken

```
POST https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token
Content-Type: application/json
{"pwd_id": "<分享ID>", "passcode": "<提取码，无则空字符串>"}
```

返回：

```json
{"status":200,"code":0,"data":{
  "stoken":"...","share_type":0,
  "author":{"nick_name":"..."},
  "title":"分享标题"
}}
```

`code != 0` 时看 `message`：提取码错误通常是 `41008` 之类，此时需要用户提供正确提取码。

## 接口 2：递归列目录

```
GET https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail
  ?pr=ucpro&fr=pc
  &pwd_id=<分享ID>&stoken=<stoken>
  &pdir_fid=<目录fid，根目录为0>
  &share_fid_token=<父目录返回的share_fid_token，根目录为空>
  &force=0&_fetch_banner=0&_fetch_share=0&_fetch_total=1
  &_sort=file_type:asc,file_name:asc
  &_page=1&_size=50
```

关键字段：

- `data.list[].file_type`：`0` = 文件夹，`1` = 文件。
- `data.list[].fid`：唯一标识。
- `data.list[].share_fid_token`：进入该子目录必须携带的令牌。
- `data.list[].size`：文件字节数。
- `metadata._size` / `_count` / `_total`：分页判断依据。

**分页坑点**：必须用 `_page` / `_size`（下划线）。曾误用 `page` / `size`，结果每页固定返回 10 条且漏掉第二页起的 4 个目录——用户要的文件恰恰在漏掉的目录里。终止条件：`_count < _size` 或 `_page * _size >= _total`。

## 接口 3：换取 CDN 下载直链

```
GET https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview
  ?fid=<文件fid>&fid_token=<share_fid_token>
  &fr=h5&pr=ucpro
  &pwd_id=<分享ID>&stoken=<stoken>
```

请求头带 `Referer/Origin: https://vt.quark.cn/`、`x-clouddrive-st: null`。

返回：

```json
{"status":200,"code":0,"data":{
  "download_url":"https://dl-c-xx-x.drive.quark.cn/....?auth_key=...&token=...&filename=..."
}}
```

拿到 `download_url` 后即可用干净会话流式下载。

### 视频文件回退

若 `rich_text/preview` 对视频返回异常，改用 `video/preview`，并依次尝试以下 base/fr/site 组合：

| base | fr | site (Referer/Origin) |
|---|---|---|
| `https://drive.quark.cn/1/clouddrive` | `h5` | `https://vt.quark.cn` |
| `https://drive.quark.cn/1/clouddrive` | `pc` | `https://pan.quark.cn` |
| `https://drive-h.quark.cn/1/clouddrive` | `h5` | `https://pan.quark.cn` |

附加参数：`resolution=low,normal,high,super,2k,4k`、`supports=fmp4,m3u8,dolby_vision`。从返回 JSON 中递归找 `http` 开头且含 `drive.quark.cn` / `dl-c-` 的渐进式文件 URL。

## 错误码与排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 取 stoken 返回非 0 | 提取码错误 / 分享失效 | 核对 `passcode`；确认链接有效 |
| detail 返回空 `list` | `pdir_fid` 或 `share_fid_token` 不对 | 根目录用 `pdir_fid=0` + 空 token；子目录用父级返回的 token |
| 只列到部分目录 | 分页参数用错 | 用 `_page`/`_size`，不要 `page`/`size` |
| file/download 401 | 游客不支持 | 改用 rich_text/preview |
| preview 返回 HTML | Referer/Origin 不对 | 设为 `https://vt.quark.cn/` |
| CDN 403 / SSL 失败 | 下载会话带了污染请求头 | 用独立干净会话，仅带 UA |
| 下载大小不符 | 直链过期 / 网络中断 | 脚本自动重试 + `.part` 断点续传 |

## 第三方解析站（备选）

开源项目 `qaiu/netdisk-fast-download` 提供在线解析（`https://lz.qaiu.top/json/parser?url=<encoded>`），但其对夸克大文件要求服务端配置会员 Cookie，且默认只解析根目录第一个文件，不支持按 fid 指定——因此本技能采用自实现的 H5 预览链路，不依赖第三方服务。
