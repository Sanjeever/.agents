---
name: paqwing
description: 通过环境变量 PAQWING_URL 和 PAQWING_API_KEY 使用自托管 PaqWing 实例中转大文件或慢速跨机文件传输。适用于 SSH/SFTP 直传偏慢或超时、文件超过直传上限、跨远端服务器互传、或需要临时可断点续传下载链接的场景。
---

# PaqWing 文件中转

## 适用边界

- **优先使用**：SSH/SFTP 直传偏慢或频繁超时；单文件超过直传工具大小上限；两台远端服务器之间互传；需要生成一个可断点续传的临时下载链接。
- **避免使用**：直传畅通的常规小文件；包含凭据、私钥、个人敏感数据或未加密生产库转储的文件（确需中转须先离线加密并获得确认）。

## 环境变量

始终从运行环境读取以下两个变量，不要猜测或硬编码实例地址：

- `PAQWING_URL`：PaqWing 实例根地址（使用时去掉末尾 `/`）。
- `PAQWING_API_KEY`：上传与管理所用的 Bearer 密钥。

规则：

- POSIX Shell 使用 `"${PAQWING_URL}"` 与 `"${PAQWING_API_KEY}"`；PowerShell 使用 `$env:PAQWING_URL` 与 `$env:PAQWING_API_KEY`。
- 当前非交互进程缺少上述变量时，可按当前操作系统与 Shell 特性在用户环境上下文中读取；仍缺失则停止并告知用户缺少哪个变量。
- 严禁打印、记录、回显或向远端服务器传输 `PAQWING_API_KEY`。

## 协议与配额核对

- 首次使用或不确定当前实例鉴权模式（`key` / `public`）及上限时，先读取 `${PAQWING_URL}/llms.txt`（需要精确字段定义时读取 `${PAQWING_URL}/openapi.json`）。
- 上传较大文件前，可凭 `PAQWING_API_KEY` 调用 `GET ${PAQWING_URL}/api/v1/transfers` 查看活跃传输与剩余配额；容量不足时先清理已不再需要的传输。

## 中转流程

临时中转默认设置最短有效期 `retention_hours=1`，传输并校验完成后立即撤销，不依赖到期清理。

### 1. 本机 → 远端

1. 本机计算源文件 SHA-256。
2. 根据文件大小选择上传方式（均携带 `Authorization: Bearer ${PAQWING_API_KEY}`）：
   - **≤ 64 MiB（单请求直传）**：将原始字节发送到 `POST ${PAQWING_URL}/api/v1/transfers?file_name=<URL编码文件名>&retention_hours=1`，`Content-Type: application/octet-stream`，记录返回的 `id` 与 `download_url`。
   - **> 64 MiB（分片上传，认证上限 5 GiB）**：
     1. `POST ${PAQWING_URL}/api/v1/uploads` 提交 JSON `{ "file_name", "size_bytes", "retention_hours": 1 }`，获取 `id` 与 `part_bytes`（通常为 32 MiB）。
     2. 按 `part_bytes` 切分文件，从第 1 片起将原始字节发送到 `PUT ${PAQWING_URL}/api/v1/uploads/{id}/parts/{part_number}`。
     3. 中断时调用 `GET ${PAQWING_URL}/api/v1/uploads/{id}` 查看已确认分片，仅补传缺失分片。
     4. 全部分片完成后调用 `POST ${PAQWING_URL}/api/v1/uploads/{id}/complete` 获取 `download_url`。
3. 远端仅凭 `download_url` 拉取文件（支持断点续传），并校验 SHA-256 与源文件一致。
4. 校验通过后，本机立刻调用 `DELETE ${PAQWING_URL}/api/v1/transfers/{id}` 撤销链接并释放配额。

### 2. 远端 → 本机 / 远端 A → 远端 B

- 严禁将 `PAQWING_API_KEY` 发送到远端服务器。
- 先通过 `${PAQWING_URL}/llms.txt` 确认实例是否处于匿名公开模式（`public`）：
  - **支持 `public` 且文件 ≤ 256 MiB**：源端不带密钥上传，保留返回的 `id`、`download_url` 和 `upload_token`；目标端用 `download_url` 拉取并校验 SHA-256；完成后立即用 `Authorization: Bearer <upload_token>` 调用 `DELETE ${PAQWING_URL}/api/v1/transfers/{id}` 撤销。
  - **纯 `key` 模式或文件超过匿名上限**：不向远端传递密钥，说明限制后改用直传或由用户自行处理。

## 跨平台命令参考

### POSIX Shell（macOS / Linux）

```sh
BASE="${PAQWING_URL%/}"

# 1. 直传（≤ 64 MiB）
curl -fsS -H "Authorization: Bearer ${PAQWING_API_KEY}" \
  -H 'Content-Type: application/octet-stream' \
  --data-binary @archive.tar.gz \
  "${BASE}/api/v1/transfers?file_name=archive.tar.gz&retention_hours=1"

# 2. 断点续传下载（仅需 download_url）
curl -fC - -o archive.tar.gz "${DOWNLOAD_URL}"

# 3. 完成后立即撤销
curl -fsS -X DELETE \
  -H "Authorization: Bearer ${PAQWING_API_KEY}" \
  "${BASE}/api/v1/transfers/${TRANSFER_ID}"
```

### PowerShell（Windows）

```powershell
$base = $env:PAQWING_URL.TrimEnd('/')

# 1. 直传（≤ 64 MiB）
curl.exe -fsS -H "Authorization: Bearer $($env:PAQWING_API_KEY)" `
  -H "Content-Type: application/octet-stream" `
  --data-binary "@archive.tar.gz" `
  "$base/api/v1/transfers?file_name=archive.tar.gz&retention_hours=1"

# 2. 断点续传下载（仅需 download_url）
curl.exe -fC - -o archive.tar.gz "$downloadUrl"

# 3. 完成后立即撤销
curl.exe -fsS -X DELETE `
  -H "Authorization: Bearer $($env:PAQWING_API_KEY)" `
  "$base/api/v1/transfers/$transferId"
```

## 收尾检查

- 核对目标文件 SHA-256 与源文件一致。
- 已调用 `DELETE /api/v1/transfers/{id}` 撤销临时链接（上传中断且放弃续传时同样需要取消，避免占用配额）。
- 清理中转过程中创建的临时打包或分片文件。
