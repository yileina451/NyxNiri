```text
Nyxuri
├── install.sh                  # 极简引导入口
├── nyxuri/                     # Python 核心引擎（零 pip 依赖）
├── shell/                      # Nyxuri Shell（自研 QML/Qt6 桌面外壳，实验性）
└── plugins/                    # 一切皆插件：桌面能力 × 供给声明
    ├── fastfetch/              # 系统信息展示
    ├── fcitx5-rime/            # 动态 Material You 输入法皮肤与配置
    ├── fish/                   # Shell 别名与实用函数
    ├── zsh/                    # Zsh 配置、补全与交互插件
    ├── greeter/                # Noctalia Greeter 登录界面集成
    ├── kitty/                  # 终端模拟器与透明度形态
    ├── mango/                  # MangoWM 窗口管理器与动作调度脚本
    ├── niri/                   # 窗口管理器与动作调度脚本
    ├── noctalia/               # 桌面外壳、主题同步、Orbit 星环与壁纸选择器
    ├── starship/               # 终端提示符
    ├── theme/                  # 共享 matugen 主题模板池
    ├── wallpapers/             # 配套壁纸与动态视频包下载钩子
    ├── xdg-desktop-portal/     # Portal 路由（主题与录屏分流）
    ├── zed/                    # 代码编辑器配置
    └── …                       # nautilus qq steam 等 18 款仅包声明插件
```

Fish 交互式启动时会显示 Fastfetch，每次轮换 Logo 和短句。`proxy_on` 不带参数时会自动探测
本机 HTTP/SOCKS 代理，也可手动传端口或主机:端口；开启后会同步给 D-Bus 和 systemd 用户服务。

首次安装可在 Fish 与 Zsh 中选择一个，默认跟随当前登录 Shell；更新时可分别同步两种配置。
选择 Zsh 会在 `~/.zshrc` 添加 Nyxuri 管理的入口，不会替你更改登录 Shell，也不会覆盖其余配置。
Zsh 提供中文 `nyxhelp`、代理与包管理助手，并用插件实现行内建议、语法高亮、模糊补全和自动配对。
启动时复用现有 Fastfetch 轮换；Kitty 显示图片 Logo，其他终端使用文字信息。
项目助手提示保留中文；Shell 自身的语法错误仍由 Zsh 输出。

配置采用原子部署。更新或切换形态时，部署器会保留你的私有改动。各应用主配置中
预置了个人挂载文件（Niri、Kitty 均有），可以直接编辑，不会被部署覆盖；按名引用的文件
（如 `~/.config/niri/monitor.kdl`）也会保留。

---

## 钩子机制与分层

钩子分为两类，存放位置和执行时机不同：

### 1. 用户部署后钩子 (`~/.config/nyxuri/hooks/`)
把个人的收尾脚本放进 `~/.config/nyxuri/hooks/`。每次正常部署（`nyxuri install` 或更新）完成后，会按文件名字典序执行其中的 `.sh` 脚本。单个脚本执行限时 30 秒；失败或超时仅记录警告，不阻塞后续流程。`nyxuri test` 会跳过用户钩子，常规卸载也会保留它们。

### 2. 插件生命周期钩子 (`plugins/<plugin>/hooks/`)
插件通过自身的 `plugins/<plugin>/manifest.toml` 声明受控副作用（如 `post_install = "setup-rime"` 或壁纸大包下载 `install-pack`）。这些钩子由插件自身持有，仅由内核事务引擎在插件启用（`nyxuri on`）、停用（`nyxuri off`）或更新重放（`replay_enabled_hooks()`）时调度执行。用户无需向此处放置文件。
