# Tank Arena — 坦克 AI 对战竞技场

一个"让 AI 写策略、自动开打"的坦克对战游戏。C++ 写的服务器负责规则和物理，
8 个 Python 客户端各自跑一段玩家写的 Python 代码来决定坦克怎么走、什么时候开火。
你可以在浏览器里实时观战、改策略、看回放。

> 想直接跑起来？跳到 [快速上手](#快速上手)。想先搞懂是怎么回事？往下看。

> 神经网络选手（模仿学习 + PPO 自博弈 + ONNX 上线）的训练与评测流程见 [`TRAINING.md`](TRAINING.md)。

---

## 这个项目到底在玩什么？

想象一个封闭的角斗场，场上有几辆坦克和一个中央堡垒。你不需要用手柄控制任何一辆——
每辆坦克背后都有一个"大脑"，那个大脑就是一段 Python 代码：

```python
def decide(state):          # 服务器每隔一小会儿就把战场情况发给你，你返回下一步动作
    return {
        "move": "N",        # 朝哪个方向走（见下方 8 个方向）
        "fire": True,       # 要不要开火
        "target_id": "T3",  # 打谁
    }
```

- **服务器（C++，`arena/`）** 才是"裁判"：它保存唯一权威的战场状态，负责移动、子弹、
  碰撞、血量、击杀、结算。客户端的返回值都要经过服务器校验才生效。
- **客户端（Python，`clients/`）** 是"选手"：连上服务器，收到 `state`（战场快照），
  调用你的 `decide(state)`，把返回的动作发给服务器。
- 你写的策略代码**运行在一个受限沙箱里**（见 [写策略](#写策略)），不能读文件、不能联网、
  不能执行系统命令——这样即使策略代码有问题也伤不到主机。

比赛打完会自动存档（排名 + 近期战绩 + 可回放的录像），10 秒后换一张随机地图继续开打。

---

## 几个概念，一次看懂

| 名词 | 是什么 |
|---|---|
| **服务器 / server** | C++ 程序 `build/tank-server`，游戏的大脑和裁判，默认监听 `http://127.0.0.1:8000` |
| **客户端 / AI** | Python 进程，一个坦克一个。启动脚本会拉起 8 个 |
| **策略 / strategy** | 每个坦克当前用的那段 Python 代码 |
| **预设 / preset** | 写好的策略模板（`presets/*.py`），一键套用 |
| **操控台 / control room** | 打开 `http://127.0.0.1:8000/` 看到的控制面板，能改参数、改代码、开/停 |
| **观战页 / spectator** | `http://127.0.0.1:8000/spectator`，只读直播，谁都能看 |
| **回放 / replay** | 每局结束存一个 `replays/replay-*.json.gz`，可逐帧重播；API 自动解压 |

---

## 快速上手

### 一键部署（推荐）

```bash
bash deploy/tank.sh deploy
```

该命令自动安装 Python 依赖、编译 C++ 服务器、创建独立运行实例并启动 8 个 AI。
打开 **http://127.0.0.1:8000/** 是操控台，**/spectator** 是纯观战页。

新机器甚至没有源码时，可直接：

```bash
curl -fsSL https://raw.githubusercontent.com/Chuck0618/tankgame/main/deploy/bootstrap.sh | bash
```

**源码与运行环境已分离**：配置、战绩、日志、回放和虚拟环境都在
`~/tankgame-instance/`（可用 `TANK_INSTANCE` 修改），不会写入 Git 工作区。
完整的生产部署、升级、迁移、Caddy 公网配置见 **[DEPLOY.md](DEPLOY.md)**。

### 开发与停止

```bash
./start.sh        # 后台启动；等价于 bash deploy/tank.sh start
./stop.sh         # 停止
./run.sh          # 前台运行（Ctrl-C 退出）
make all          # 只编译服务器
make test         # 单元与集成测试
```

只想本机测试或换端口：`TANK_HOST=127.0.0.1 TANK_PORT=18000 TANK_INSTANCE=/tmp/tank-test bash deploy/tank.sh deploy`。

### 6. 重新编译（改了 C++ 代码后）
```bash
make all
```

---

## 写策略

### `decide(state)` 的约定
服务器会不断给你发 `state`（一个 Python dict），常用字段：

```python
state = {
  "me":      {"id": "T1", "x": ..., "y": ..., "hp": ..., "ammo": ...,
              "alive": True, "cooldown_ready": True, "turret_angle": ...,
              "wall_touching": False, ...},
  "enemies": [{"id": "T2", "x": ..., "y": ..., "distance": ..., "hp": ...,
               "fortress": False, ...}, ...],
  "bullets": [{"x": ..., "y": ..., "vx": ..., "vy": ..., "owner_id": "T2",
               "ignore_walls": False}, ...],
  "walls":   [{"x": ..., "y": ..., "w": ..., "h": ...}, ...],
  "ghosts":  [...],
  "map_width": 960, "map_height": 600,
  "time_left": 90.0, "frame_id": 1234,
}
```
方向用 8 方位 + 停留字符串：`"N" "NE" "E" "SE" "S" "SW" "W" "NW" "STAY"`。

在操控台的代码编辑框里改代码、点保存，对应坦克**下一帧**就会用新逻辑，无需重启。

### 十六个内置预设
`presets/` 里有 16 个风格各异的现成策略（狙击、绕圈、莽夫、苟命……），
在操控台一键套用，也可以"另存为自定义预设"，会写进 `presets/` 并在下次启动自动加载。

### ⚠️ 沙箱限制（很重要）
你的策略代码是**不可信输入**，会被两道关卡检查：

1. **服务器保存时**（C++）：粗筛明显危险的写法，直接拒绝保存。
2. **客户端执行前**（Python `clients/sandbox.py`）：更严格的 AST 检查 + 受限运行环境。

因此策略里**只能**：
- 导入这些标准库：`math, heapq, itertools, functools, random, statistics,
  collections, copy, json, time`
- 使用普通内置函数（`len`、`min`、`max`、`abs`、`round`、`zip` 等）

**不允许**：`os / sys / subprocess / socket / open / eval / exec` 这类文件、网络、
反射操作，也不允许访问 `__dunder__`（如 `__class__`、`__globals__`）之类的逃逸入口。
违反会被拒绝保存或让该坦克安全地原地停住——这是为了保护主机，不是 bug。

---

## 改比赛参数（操控台）

操控台"Live simulation controls"区域可以热改并持久化：比赛时长、血量、速度、
子弹伤害/击退、弹药、墙体伤害、中央堡垒、白色幽灵等。改完点 **Apply parameters**
立即对当前引擎生效，并写回 `config/match.json`。

其中 **Replay storage（GB）** 是**录像存储上限**，默认 **100 GB**：
每局结束服务器按 ID（时间戳）从旧到新删除录像文件，直到实际落盘大小不超过这个上限；
**最新一局永远保留**。把数值调小会**立刻**触发清理。想临时看某局的回放，记得别让它被裁掉。
新录像以 gzip 保存（实测约为原 JSON 的 4%～5%），API 仍返回原 JSON；`latest` 直接解析
最新录像，不再写第二份 `latest.json`。jingdong 生产上限为 **10 GB**，只保存本地新回放。

命令行临时改参数：
```bash
./build/tank-server --port 8000 --match-seconds 60 --no-auto-start
```

---

## 排名、计分与历史

- **排名按玩家名永久保存**（`data/stats.json`），不按进程或坦克 ID。改名会带着战绩一起改。
- 结算计分：**存活 > 击杀数 > 剩余血量**；名次积分 4-2-1，并列有专门的平分规则。
- **近期战绩**（`data/history.json`）保留最近 **20** 场，操控台和 `/history` 都能看。
- "Clear history" 只清排名和近期战绩，**不删录像文件**。

---

## 目录里都有什么

```
arena/        C++ 服务器源码：引擎、网络、结算、录像（编译成 build/tank-server）
clients/      Python AI 客户端与启动器（mock.py 跑策略，sandbox.py 做安全检查）
presets/      16 个内置策略 + 你自己另存的自定义预设（.py）
config/       运行时配置：roster.json（谁上场）、strategies.json（各人代码）、match.json（参数）
data/         永久数据：stats.json（排名）、history.json（近期战绩）
replays/      每局录像 replay-*.json.gz（gzip 落盘，受"存储上限"管理）
public/       前端：操控台 index.html、观战 spectator.html、历史 history.html 及 js/css
tests/        单元 + 集成 + 浏览器测试
docs/         更细的协议与提示词文档
third_party/  已内置的 C++ 依赖（asio / websocketpp / json）
run.sh        前台启动；start.sh/stop.sh 后台启动与停止；Makefile 编译与测试
```

---

## 测试

```bash
make unit          # C++ 引擎单元测试
make integration   # 起服务器 + Python 客户端的端到端测试
make test          # 上面两个都跑
```
浏览器自动化测试用 Playwright（见 `tests/browser.py`），需要能访问已部署的 HTTPS 入口时
设置环境变量 `ARENA_URL`。

---

## 部署与访问入口（概要）

- **标准部署与一键安装见 [`DEPLOY.md`](DEPLOY.md)**：源码与运行实例分离，实例默认在
  `~/tankgame-instance/`。
- **生产只部署在 jingdong**：源码 `/home/jingdong/apps/tank`，实例
  `/home/jingdong/apps/tank-instance`，回放保存在实例本地目录并 gzip 压缩，不再写 NFS；
  本地不做持久生产部署。
  生产运维详见 [`SERVER_RUNTIME.md`](SERVER_RUNTIME.md)。
- 公网访问走两条独立链路：`tankgame.huchq.cn`（frp 隧道）与 `tankgame2.huchq.cn`（Mesh 直连）。
  观战对所有人开放；**操控台、所有写操作、策略代码读取需要登录**（basic_auth）。
- 完整运维说明见 [`SERVER_RUNTIME.md`](SERVER_RUNTIME.md)，完整使用手册见
  [`public/USER_GUIDE.md`](public/USER_GUIDE.md)。

---

## 常见问题（FAQ）

**编译报找不到 asio / websocketpp？** 确认 `third_party/` 是完整的，别单独拷贝 `arena/`。

**启动后浏览器打不开 8000 端口？** 多半是被占用了。`ss -tln | grep 8000` 看占用，
或换端口 `./build/tank-server --port 8080`。

**AI 不动、日志里 `strategy error`？** 多半是策略触犯了上面的沙箱限制。检查代码里有没有
被禁的 import / dunder，改成只算不调外部世界。

**`aiohttp` 装不上 / 版本不匹配？** 用仓库自带的虚拟环境：`.venv/bin/pip install -r requirements.txt`。

**录像占太多空间？** 在操控台把 **Replay storage (GB)** 调小即可，服务器会自动删最旧的。

---

## License

MIT，见 [LICENSE](LICENSE)。
