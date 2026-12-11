# 连接 AI 教程（发行版）

软件内置一个本地 HTTP 服务，让 AI 实时读写**正在运行**的地图编辑器。只监听 `127.0.0.1`，所有编辑操作进撤销栈，可 Ctrl+Z 撤回。无需安装额外软件。

## 1. 确认服务已开启

菜单「设置 → 本地 AI 控制服务」打勾（默认开启）。状态栏会显示服务地址。

## 2. 找到令牌

```
config/local_service_token.txt
```

首次启动时自动生成，一行 32 位十六进制串。⚠️ 等同于本机编辑器控制权，**不要外传、不要发给别人**。

## 3. 测试连通

打开命令行，在发行版目录下执行：

```bat
curl http://127.0.0.1:8765/ping
```

返回 `{"ok":true,...}` 即正常。

## 4. 把这些信息交给 AI

```
本机铁锈地图编辑器控制接口：
地址：http://127.0.0.1:8765
鉴权：每个请求带 header  X-Auth-Token: <令牌>
先调用 GET /help 查看全部可用能力，再按下面流程操作。
```

## 5. 常用接口

| 用途 | 请求 |
|---|---|
| 连通测试 | `GET /ping`（免令牌） |
| 全部能力 | `GET /help` |
| 地图摘要 | `GET /summary` |
| 当前状态 | `GET /state` |
| 图层列表 | `GET /layers` |
| 某层对象 | `GET /objects?layer=名字` |
| 触发器 | `GET /triggers` |
| 读瓦片 | `GET /cells?layer=名字&x=0&y=0&w=10&h=10` |
| 窗口截图 | `GET /screen`（base64 PNG） |
| 执行单个操作 | `POST /action`，体 `{"action":"...",参数...}` |
| 批量导入 | `POST /summary/import`，体 `{"ops":[{"action":"...",参数...}, ...]}` |

示例（画一格瓦片）：

```bat
curl -X POST http://127.0.0.1:8765/action -H "X-Auth-Token: <令牌>" -H "Content-Type: application/json" -d "{\"action\":\"draw_cells\",\"layer\":\"Ground\",\"cells\":[[2,3,5]]}"
```

## 6. 典型 AI 工作流

1. `GET /summary` + `GET /triggers` + `GET /cells` 了解地图现状
2. AI 分析后生成 `ops` 指令序列
3. `POST /summary/import` 一次导入
4. `GET /screen` 目视确认
5. 不满意就 `POST /action {"action":"undo"}`

## 7. 常见问题

**连不上**：确认软件已启动、菜单里服务是打勾状态；若改过端口，用新端口。

**401 / 鉴权失败**：令牌复制错了，或令牌文件被删后重新生成了——重新读 `config/local_service_token.txt`。

**改端口 / 关服务**：编辑 `config/app_config.json` 顶层 `local_service`：

```json
{"enabled": true, "host": "127.0.0.1", "port": 8765}
```

改完需重启软件生效。

---

更多细节（全部 action 参数、实现说明）见源码仓库 `config/LOCAL_SERVICE_API.md`。
