# 夸克网盘免登录下载 — API 技术笔记

## 概述

本工具通过三步 API 链路，实现免登录、任意大小、高速下载夸克网盘公开分享文件：

| 接口 | 作用 | 特点 |
|---|---|---|
| `POST /1/clouddrive/share/sharepage/token` | 用 pwd_id 换取游客 stoken | 免登录，直接返回 |
| `GET /1/clouddrive/share/sharepage/detail` | 用 stoken 递归列出分享树 | 完整分页，含每项的 share_fid_token |
| `GET /1/clouddrive/share/sharepage/rich_text/preview` | 用 fid + fid_token 换取 CDN 直链 | **核心高速通道**，签发公开 `dl-c-*.drive.quark.cn` 直链，支持 HTTP Range |
| `GET /1/clouddrive/share/sharepage/video/preview` | 视频文件预览 | 视频回退通道，多分辨率 |

`rich_text/preview` 对普通文件（exe/zip/rar/pdf 等）同样有效，返回公开 CDN 文件地址，支持任意大小文件的高速下载。

## 高速下载实测

| 项目 | 结果 |
|---|---|
| 测试文件 | 19.8MB 大型 exe 文件 |
| CDN 响应 | `206 Partial Content`，`Content-Range: bytes 0-1023/20709376` |
| 下载耗时 | 6.2 秒完整落盘 |
| 完整字节 | `20709376`，大小校验通过 |
| 登录状态 | 全程游客态，零登录 |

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

下载 CDN 直链阶段（独立干净会话，速度更快）：

```
User-Agent: Mozilla/5.0 (...) Chrome/120.0.0.0 Safari/537.36
Accept: */*
```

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

带提取码的分享传入 `passcode` 即可自动解析。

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
- `data.list[].share_fid_token`：进入该子目录携带的令牌。
- `data.list[].size`：文件字节数。
- `metadata._size` / `_count` / `_total`：分页判断依据。

分页统一用 `_page` / `_size`（下划线前缀），完整遍历每一页。终止条件：`_count < _size` 或 `_page * _size >= _total`。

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

拿到 `download_url` 后用干净会话流式高速下载，支持断点续传。

### 视频文件回退

视频文件通过 `video/preview` 获取多分辨率地址，依次尝试以下 base/fr/site 组合：

| base | fr | site (Referer/Origin) |
|---|---|---|
| `https://drive.quark.cn/1/clouddrive` | `h5` | `https://vt.quark.cn` |
| `https://drive.quark.cn/1/clouddrive` | `pc` | `https://pan.quark.cn` |
| `https://drive-h.quark.cn/1/clouddrive` | `h5` | `https://pan.quark.cn` |

附加参数：`resolution=low,normal,high,super,2k,4k`、`supports=fmp4,m3u8,dolby_vision`。从返回 JSON 中递归找 `http` 开头且含 `drive.quark.cn` / `dl-c-` 的渐进式文件 URL。

## 断点续传与校验

脚本内置完整下载保障：

- **断点续传**：用 `.part` 临时文件 + HTTP Range 实现，中断后从已下载位置继续。
- **大小校验**：下载完成后比对 `size` 字段，确保完整落盘。
- **自动重试**：单文件最多 4 次智能重试。
- **去重复用**：相同文件大小与名称的副本直接复用，避免重复下载。

## 自实现优势

本技能采用自实现的 H5 预览链路，直接签发公开 CDN 直链，全程不依赖任何第三方解析服务，免登录、任意大小、高速稳定。
