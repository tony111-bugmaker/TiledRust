# 同步到 GitHub 开源版

把本地最新代码发布到 GitHub 仓库 `tony111-bugmaker/TiledRust` 的标准流程。

## 先分清两个目录

| 目录 | 用途 | 特点 |
|---|---|---|
| `<项目目录>\` | **主目录**，平时开发改代码、跑测试的地方 | 含本机真实路径，不能直接发布 |
| `<项目目录>\GitHub开源版\` | **发布目录**，GitHub Desktop 关联的仓库 | 已脱敏，push 的就是这里的内容 |

⚠️ GitHub Desktop 里看到的是**发布目录**，不是主目录。在主目录改了文件，Desktop 里不会有任何变化——必须先跑同步脚本。

## 标准流程（三步）

### 第 1 步：主目录开发、测试

照旧在主目录改代码、跑回归，确认功能正常。

### 第 2 步：同步 + 脱敏

在主目录打开命令行，执行：

```
.venv\Scripts\python.exe tools\sync_opensource.py
```

会打印变更了哪些文件。想先看看会动哪些文件、不实际写入，加 `--dry-run`：

```
.venv\Scripts\python.exe tools\sync_opensource.py --dry-run
```

脚本做的事：
- 同步 `rwmap/`、`config/`、`docs/`、`examples/` 到发布目录；
- 自动把本机路径替换成占位符（`<游戏目录1.15>` → `<游戏目录1.15>`、`<用户目录>` → `<用户目录>`、`<Tiled目录>` → `<Tiled目录>`、`<项目目录>` → `<项目目录>`），避免泄露隐私；
- 保留发布目录专属文件：`README.md`、`README-开发日志.md`、`.gitignore`、`LICENSE`（不会被覆盖）；
- 跳过运行时联机数据 `config/collab_sync/`（加入房间后解包的地图/图集副本）与 `config/collab_identity.json`（本机联机身份），二者不进仓库；
- 删除已废弃的 `rwmap/widgets/units_dock.py`；
- 按字节读写，原样保留 LF 换行符，避免 git 显示整文件改动。

### 第 3 步：GitHub Desktop 提交并推送

1. 打开 GitHub Desktop，顶部应显示 `Current repository: TiledRust` / `Current branch: main`；
2. 左侧 **Changes** 里会列出刚才同步过来的变更；
3. 底部写一句提交说明（如 `同步最新代码`）；
4. 点 **Commit to main**；
5. 点 **Push origin**，完成发布。

推送后刷新 `https://github.com/tony111-bugmaker/TiledRust` 即可看到最新代码。

## 备用：命令行推送

如果不想开 GitHub Desktop，双击发布目录里的 `push_to_github.bat` 即可推送。

- 脚本里写死了 git 的绝对路径（本机 git 是 WorkBuddy 便携版，没进系统 PATH）：
  `D:\workbuddy\resources\vendor\PortableGit\mingw64\bin\git.exe`
- 用的是普通 `git push`（不是 force），只在本地领先远程时有效；
- 认证已通过浏览器完成并缓存，正常情况无需再登录。若换机器或凭据失效，需重新登录一次 GitHub。

等价的手动命令（在发布目录执行）：

```
git push origin main
```

## 常见问题

**顶部按钮显示 "Publish branch" 而不是 "Push origin"**
说明本地分支没关联远程。执行一次（在发布目录）：

```
git branch --set-upstream-to=origin/main main
```

正常情况下已经配置好了，不需要重复操作。

**Changes 里没有出现刚改的文件**
八成是只改了主目录、忘了跑第 2 步的同步脚本。

**担心把本机路径传上去**
同步脚本会自动脱敏。推送前可在发布目录执行下面的命令，输出为空即没有残留路径：

```
grep -rInE "<用户目录>|D:[\\/]Rusted Warfare1|D:[\\/]Tiled|D:[\\/]TRAE" rwmap config docs mobile --include="*.py" --include="*.json" --include="*.md" --include="*.html"
```

（Windows 下可用 Git Bash 执行该命令。）
