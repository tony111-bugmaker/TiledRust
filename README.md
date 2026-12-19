# 铁锈战争专用地图编辑器（rwmap）

基于 PySide6 的桌面地图编辑器。借鉴 Tiled 的文档模型 / 图层 / 图块集 / 撤销栈 / Dock 面板架构，专为《铁锈战争》(Rusted Warfare) 的 TMX 地图格式适配。

**保真写回**是核心设计：只改被编辑图层的 `<data>`，不改层顺序与未知属性，官方 1.14 / 1.15 地图可直接打开再保存。

当前版本 **v1.1.0**（新增多人联机协作）。Windows 安装包见 [`发行版/`](发行版/)，历史版本全部保留。

> 完整开发记录（40+ 轮迭代、已知坑、验收细节）见 [README-开发日志.md](README-开发日志.md)。

## 功能

- 打开 / 编辑官方 `1.14`、`1.15` `.tmx` 地图，正确渲染 5 层
- 图层面板：Tiled 风格（行内眼睛/锁、图标按钮栏、双击重命名、右键菜单）；新建按钮点击弹「瓦片层 / 对象层」菜单并加在最底层、锁定按钮批量锁定/解锁其它所有层
- 图块集面板：底部标签栏 + 整图集视图 + 矩形框选盖章
- 绘制时自动地图（官方 `rules.txt`，Ground / Items 实时过渡）；支持自定义规则导入，入口收敛到「地图」菜单（见 [自动映射规则指南.md](docs/自动映射规则指南.md)）
- 画笔 / 橡皮 / 临时吸管（I 键或 Alt+左键）、框选复制粘贴移动、Ctrl+Z/Y 撤销
- 钢笔 / 贝塞尔曲线，接入自动地图
- 对象编辑：矩形/椭圆/点/多边形/折线/图块/模板/文字/图片，8 手柄缩放
- 触发器语义编辑 + 节点图视图（节点布局随对象层一起联机同步）
- 多人联机协作（房间制，瓦片/对象/文档/节点图实时同步，撤销隔离），详见 [多人联机协作.md](docs/多人联机协作.md)
- 随机生成单位（按分类筛选、权重）、单位检测
- 缩略图、导出到 `mods/maps`、`.rwmod` 打包
- 完整「地图」菜单：添加图集文件 / 外部图集 / 规则图集、自动映射、自动裁剪、转到图块、切换图集、地图属性编辑
- 翻转/旋转整图（4 个变换按钮在对象工具栏最右）、自动裁剪、调整地图尺寸（拖动预览 + 溢出连通块红框）、新建地图（宽 / 高 / 图集三项）
- 面板布局自定义（显隐、导入/导出 JSON）
- 深色双色主题（近黑 `#1e1e1e` + 深灰 `#2a2e34`，详见 [docs/双色暗色主题.md](docs/双色暗色主题.md)）

## 运行

需要 **Python 3.10+**（开发用 3.12）。

```bash
python -m venv .venv
# Windows
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python.exe run.py
# Linux / macOS
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

- 不自动打开示例地图：`python run.py --no-sample`
- 无 GUI 跑探针：`python run.py --probe`

依赖仅三项：`PySide6>=6.8`、`Pillow>=10`、`lxml>=5`（见 `requirements.txt`）。
**Tiled 不是运行依赖**——软件直接解析 TMX/TSX，无需安装 Tiled。

## 配置

首次运行前编辑 `config/profiles/rw115.json`（或 `rw114.json`），把占位符换成你本机的实际路径：

| 字段 | 含义 |
|---|---|
| `game_root` | 游戏本体目录（含 `assets/maps`） |
| `tilesets_root` | 图集目录（含 `units.tsx` 等） |
| `mods_maps` | 自定义地图目录 |
| `export_dir` | 导出目录 |
| `tiled_exe` / `rasterizer_exe` | 仅缩略图渲染用，可留空 |
| `sample_map` | 启动示例地图 |

`config/app_config.json` 的 `game_roots` 同样替换为实际路径。也可用环境变量 `RW_GAME_ROOTS`（多个目录用 `;` 或 `:` 分隔）辅助定位。

`config/unit_names.json` 是单位中文名对照表（随仓库附带，无需重新生成）。

## 目录

```
rwmap/
  app/        主窗口、状态、面板布局
  commands/   QUndoCommand 撤销命令
  document/   MapDocument / 图层 / 对象 / 属性 / 版本配置
  io/         TMX / TSX 读写、XML 保真
  net/        联机房间、瓦片变化钩子（v1.1.0）
  rw/         自动映射、导出、触发器、单位、.rwmod 打包
  tilesets/   图集加载与缓存、游戏定位
  tools/      画笔 / 橡皮 / 填充 / 吸管 / 选择 / 钢笔
  view/       QGraphicsView 场景与渲染
  widgets/    各 Dock 面板与对话框
  probe/      开发探针（可视化自测用）
  tests/      unittest 回归套件
config/       版本配置与单位名表
docs/         功能对照、自动映射规则、主题、速查表
examples/     验证截图与演示脚本
mobile/       手机版源码（Capacitor + Android SAF），src/ 为前端核心
logo/         软件 logo 生成脚本与各尺寸图片
tools/        辅助脚本与 Inno Setup 简体中文语言包
发行版/        Windows 安装包（当前 v1.1.0，历史版本全保留）
制作安装包.iss / 铁锈地图编辑器_发行版.spec / 打包发行版.bat
```

## 文档

- [Tiled菜单与铁锈地图编辑器功能对照清单.md](docs/Tiled菜单与铁锈地图编辑器功能对照清单.md)
- [自动映射规则指南.md](docs/自动映射规则指南.md) — 规则写法与官方规则实测
- [双色暗色主题.md](docs/双色暗色主题.md)
- [软件UI色卡.md](docs/软件UI色卡.md)
- [多人联机协作.md](docs/多人联机协作.md) — 房间流程、同步范围、延迟优化、安全限制
- [铁锈地图_属性与指令速查.md](docs/铁锈地图_属性与指令速查.md)
- [LOCAL_SERVICE_API.md](config/LOCAL_SERVICE_API.md) — 本地 AI 控制服务完整 API

## 连接 AI（本地控制服务）

软件内置一个 HTTP 服务，让 AI 实时读写**正在运行**的地图编辑器。只绑定 `127.0.0.1`，所有编辑操作进撤销栈、可 Ctrl+Z 撤回。无需第三方依赖。

**1. 启动服务**

菜单「设置 → 本地 AI 控制服务」打勾（默认开启）。首次启动会自动生成令牌到 `config/local_service_token.txt`。状态栏会显示地址。

**2. 取令牌**

```
config/local_service_token.txt    # 一行 32 位十六进制串
```

**3. 连通测试**

```bash
curl http://127.0.0.1:8765/ping
curl -H "X-Auth-Token: $(cat config/local_service_token.txt)" http://127.0.0.1:8765/help
```

**4. 给 AI 的地址与调用方式**

```
地址：http://127.0.0.1:8765
鉴权：所有请求带 header  X-Auth-Token: <令牌>
查能力：GET /help          （返回全部 action 及参数）
看地图：GET /summary       （尺寸/图层/对象/触发器/图集）
改地图：POST /action       {"action":"draw_cells","layer":"Ground","cells":[[2,3,5]]}
批量改：POST /summary/import  {"ops":[{"action":"...",参数...}, ...]}
看画面：GET /screen        （base64 PNG）
```

典型流程：AI 先 `GET /summary` + `GET /triggers` + `GET /cells` 了解地图 → 生成 `ops` → `POST /summary/import` 一次导入 → `GET /screen` 目视确认 → 不满意 `POST /action {"action":"undo"}`。

**5. 配置项**（`config/app_config.json` 顶层 `local_service`）

```json
{"enabled": true, "host": "127.0.0.1", "port": 8765}
```

⚠️ 令牌等同于本机编辑器控制权，**不要外传 / 不要提交到仓库**（`config/local_service_token.txt` 已在 `.gitignore`）。改端口或关服务后需重启软件。完整端点、参数与实现位置见 [config/LOCAL_SERVICE_API.md](config/LOCAL_SERVICE_API.md)。

## 多人联机（v1.1.0）

菜单「协作 → 创建房间 / 加入房间 / 当前房间」。房主开 TCP 服务（默认端口 8766，可设密码与人数上限），成员用 IPv4 / 全局 IPv6 / 域名直连；加入时先询问本机未保存作品如何处理，随后加载房主当前打开的地图与图集。瓦片、对象、节点图布局实时增量同步，远端改动不进本机撤销栈。

协议为明文 TCP + JSON Lines，**无 TLS**，请只在可信网络/VPN 中使用；公网联机需在路由器/防火墙放行端口。完整说明与限制见 [多人联机协作.md](docs/多人联机协作.md)。

## 测试

改动代码后，优先只跑受影响的测试（按改动文件自动选择相关模块，避免每次跑全量）：

```bash
.venv\Scripts\python.exe -m rwmap.tests.run_impacted rwmap/widgets/transform_icons.py
.venv\Scripts\python.exe -m rwmap.tests.run_impacted --list <改动文件...>   # 预览命中
.venv\Scripts\python.exe -m rwmap.tests.run_impacted --all                  # 全量
```

也可以直接跑 unittest：

```bash
QT_QPA_PLATFORM=offscreen python -m unittest discover -s rwmap/tests -t .
```

全量 706 例 / 63 个模块（部分测试读取官方地图资产，需先配置游戏路径）。

## 许可

MIT License —— 见 [LICENSE](LICENSE)。

铁锈战争 (Rusted Warfare) 是 Corroding Games 的注册商标。本仓库为独立开发的第三方工具，不含游戏本体资产；地图与图集资源请从你合法持有的游戏安装目录读取。
