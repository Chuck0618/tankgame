# Tank Arena 部署说明书

本文把**仓库源码**和**部署运行环境**彻底分开：

- **Git 仓库**：C++ 引擎、Python 客户端、前端、内置策略、默认配置示例、部署脚本。
- **运行实例**（默认 `~/tankgame-instance`，可在仓库外任意位置）：真实配置、战绩、回放、日志、Python 虚拟环境。服务器运行时产生的一切写入都发生在实例目录，**不会污染 Git 工作区**。

## 1. 目录结构

```text
tankgame/                      # Git 源码（只读使用，可用 git pull 升级）
├── arena/                     # C++ 服务器与引擎
├── clients/                   # Python AI 客户端与沙箱
├── presets/                   # 内置/交付策略源码
├── public/                    # 浏览器前端
├── config/
│   ├── strategies.example.json
│   ├── roster.example.json
│   └── match.example.json
└── deploy/
    ├── bootstrap.sh           # 新机器一键引导（clone + deploy）
    ├── tank.sh                # 安装/启动/停止/升级统一入口
    └── caddy-10004.json       # 公网 Caddy 示例

~/tankgame-instance/           # 运行实例（部署状态，不进 Git）
├── config/*.json              # 真实配置；控制面板修改会写回这里
├── presets/                   # 服务器运行时读取的策略文件（含面板自定义预设）
├── public -> 源码/public      # 前端只读软链
├── data/                      # stats.json / history.json
├── replays/                   # 比赛回放（自动按容量清理）
├── logs/                      # server.log / clients.log / PID
├── .venv/                     # 独立 Python 环境
└── deployment.env             # 本实例端口、源码路径等
```

## 2. 一键部署

### 新机器（推荐）

```bash
curl -fsSL https://raw.githubusercontent.com/Chuck0618/tankgame/main/deploy/bootstrap.sh | bash
```

该命令会自动：克隆/更新仓库 → 检查依赖 → 创建虚拟环境并安装 `aiohttp` → 编译 C++ 服务器 → 初始化实例配置 → 启动 8 个 AI → 健康检查。

完成后访问：`http://服务器IP:8000/`。

> 私有仓库请使用下面的"已有源码"方式，或先配置 GitHub 凭据。

### 已有源码

```bash
cd tankgame
bash deploy/tank.sh deploy
```

只执行安装不启动：`bash deploy/tank.sh install`。

### 依赖

Debian/Ubuntu 下脚本会尝试自动安装：

```bash
sudo apt-get install -y build-essential zlib1g-dev python3 python3-venv python3-pip curl git
```

其他发行版请预先安装等价依赖（C++17 编译器、make、Python 3.10+、venv、curl）。设置 `TANK_INSTALL_DEPS=0` 可禁止脚本调用 apt。

### Docker（可选）

```bash
docker build -t tankgame .
docker run -d --name tankgame -p 8000:8000 -v tankgame-instance:/instance tankgame
```

源码在容器 `/app`，所有运行状态在卷 `/instance`；重建镜像不会丢失挂载卷中的配置和战绩。

### jingdong 生产实例

生产只在 jingdong 运行，本地不做持久部署。登录 jingdong 后：

```bash
cd /home/jingdong/apps/tank
bash deploy/jingdong.sh deploy   # 首次安装/启动
bash deploy/jingdong.sh update   # 以后更新
```

该入口固定使用 `/home/jingdong/apps/tank-instance`，回放保存在实例的本地
`replays/` 目录（gzip，容量上限 10 GB），不再写 NFS。更新时若发现旧的 NFS 软链，
只解除软链并新建本地目录，NAS 上的旧文件保持不变且不导入。Caddy 继续代理
`127.0.0.1:8000`，公网入口不变。需要临时验证时可用 `TANK_PORT=8001 bash deploy/jingdong.sh start` 起预发实例。

## 3. 常用命令

```bash
bash deploy/tank.sh start      # 后台启动并做健康检查
bash deploy/tank.sh stop       # 停止服务器与全部 AI
bash deploy/tank.sh restart    # 重启
bash deploy/tank.sh status     # 查看进程与 /api/health
bash deploy/tank.sh logs       # 跟踪服务器/客户端日志
bash deploy/tank.sh run        # 前台运行（Ctrl-C 停止，适合调试）
bash deploy/tank.sh update     # git pull + 重新安装；运行中则自动重启
```

开发时也可以使用仓库根目录的 `bash run.sh`（前台）、`bash start.sh`、`bash stop.sh`，它们只是上述命令的包装。

## 4. 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `TANK_INSTANCE` | `~/tankgame-instance` | 运行实例目录；测试/多实例部署时必改 |
| `TANK_PORT` | `8000` | HTTP/WebSocket 端口 |
| `TANK_HOST` | `0.0.0.0` | 监听地址；仅本机测试用 `127.0.0.1` |
| `TANK_AUTO_START` | `1` | `0` 时等待面板手动开始 |
| `TANK_REPLAYS_DIR` | 空（实例内） | 外置回放目录；显式设为空会切回实例本地存储，旧外置软链只解除、目标文件不删除 |
| `TANK_SRC` | 脚本所在仓库 | 源码目录（一般无需设置） |
| `TANK_INSTALL_DEPS` | `1` | 缺依赖时是否允许 apt 自动安装 |
| `TANK_HOME` | `~/tankgame` | bootstrap 的 clone 位置 |
| `TANK_REPO_URL` | GitHub 仓库地址 | bootstrap 使用，可指向私有镜像 |
| `TANK_BRANCH` | `main` | bootstrap 分支 |

示例（在 18000 端口起一个完全独立的测试实例）：

```bash
TANK_INSTANCE=/tmp/tank-test TANK_HOST=127.0.0.1 TANK_PORT=18000 bash deploy/tank.sh deploy
```

多实例互不干扰：各自拥有独立配置、数据和日志，但共用同一份源码与二进制。

## 5. 升级与备份

```bash
bash deploy/tank.sh update
cp -a ~/tankgame-instance/config ~/backup/config-$(date +%F)   # 建议定期备份配置
```

`update` 会同步内置策略文件，但**不会覆盖**实例的 `config/*.json`。战绩与回放始终保留在实例目录。

## 6. 修改/上线策略

运行中无需重启，使用服务器原生热更新 API：

```bash
python3 - <<'PY'
import json, urllib.request
code = open('presets/chuck-heritage-v4-最强版-20261216.py', encoding='utf-8').read()
config = json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/strategies'))['players']['Chuck']
config.update(code=code, preset='custom')
req = urllib.request.Request('http://127.0.0.1:8000/api/strategies',
    data=json.dumps({'player':'Chuck','config':config}).encode(),
    headers={'Content-Type':'application/json'}, method='POST')
print(json.load(urllib.request.urlopen(req))['ok'])
PY
```

服务器会立即推送给对应 AI，并原子写入实例的 `config/strategies.json`，重启后仍有效。交付策略同时放入仓库 `presets/` 便于版本管理。

## 7. 公网部署（Caddy）

内网 C++ 服务保持默认端口，由 Caddy 终结 HTTPS 并反向代理。参考 `deploy/caddy-10004.json`；核心关系：

```text
https://你的域名:10004  →  Caddy  →  http://127.0.0.1:8000
```

WebSocket（`/ws/ai`、`/ws/viewer`、`/ws/spectator`）使用同一代理，无需额外端口。观战只读入口为 `/spectator`。

可选 systemd 托管（把路径替换为实际路径）：

```ini
[Unit]
Description=Tank Arena
After=network.target

[Service]
Type=simple
User=tankai
Environment=TANK_INSTANCE=/home/tankai/tankgame-instance
Environment=TANK_HOST=127.0.0.1
Environment=TANK_PORT=8000
ExecStart=/home/tankai/tankgame/deploy/tank.sh run
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

## 8. 从旧的"仓库内运行"部署迁移

旧版直接在源码目录写 `config/`、`data/`、`replays/`。迁移不会删除任何历史数据：

```bash
cd /path/to/tankgame
export TANK_INSTANCE=/home/tankai/tankgame-instance   # 按实际用户调整

bash deploy/tank.sh install
cp config/strategies.json config/roster.json config/match.json "$TANK_INSTANCE/config/"
# 可选：保留历史战绩和回放（41G 回放建议 mv 而不是 cp）
mv data "$TANK_INSTANCE/" 2>/dev/null || true
mv replays "$TANK_INSTANCE/" 2>/dev/null || true

bash stop.sh                 # 停止旧实例
bash deploy/tank.sh start    # 启动分离后的实例
```

迁移后，源码目录可安全 `git status`：不会再出现运行时配置/战绩改动。

## 9. 故障排查

| 现象 | 处理 |
|---|---|
| 启动健康检查失败 | 查看 `实例/logs/server.log` 与 `clients.log`；常见为端口占用或 Python 依赖缺失 |
| `python3 -m venv` 失败 | Debian/Ubuntu 安装 `python3-venv` 后重跑 install |
| AI 未连接 | `curl http://127.0.0.1:8000/api/health`；检查 `clients.log`，确认实例 `config/roster.json` |
| 页面 404 | 实例的 `public` 软链应指向源码 `public/`；重新运行 install 可修复 |
| 策略不生效 | 检查 `/api/strategies` 返回代码与预期是否逐字节一致；沙箱限制为 20000 字节且禁止文件/网络/系统调用 |
| 回放占盘 | `config/match.json` 的 `replay_storage_gb` 控制实际上限，服务器自动清理最旧回放；新文件为 `.json.gz`，API 自动解压 |
