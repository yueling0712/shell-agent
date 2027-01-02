# shell（shell agent）

一个**完全本地运行**的 AI agent：模型是自己从零训练的小型语言模型，不调用 OpenAI、Claude、豆包或任何在线大模型；闲聊用本地模型生成，查资料和改文件用内置工具完成。

官网（功能介绍 + 截图）：<https://yueling0712.github.io/shell-agent/>　下载：<https://github.com/yueling0712/shell-agent/releases/latest>

```
shell.exe（tkinter 界面 / CLI）
  ├── ShellIntent   自研意图分类器（9 类）
  ├── ShellLM       自研小型 Transformer，约 30 万参数
  ├── 本地知识库     275 条对话的混合检索
  └── 工具层        联网搜索 / 网页抽取 / 文件读写改
```

## 它到底能干什么

| 能力 | 说明 | 例子 |
| --- | --- | --- |
| 闲聊 | 知识库检索 → 关键词规则 → ShellLM 生成，全程不上网 | 「今天有点累」「讲个笑话」 |
| 联网查资料 | 必应搜索 + 结果摘要，失败自动换引擎 | 「帮我查一下 Python 的 asyncio 怎么用」 |
| 接不住就上网查 | 知识性问题本地答不出时，自动搜 5 条、打开前 3 篇正文，摘几句结论并标来源，**不再只甩链接列表** | 「asyncio 是什么」 |
| 读网页 | 贴链接即可抽取正文 | 「看看 https://example.com 写了什么」 |
| 新建文件 | 在工作目录里建文件并写入内容 | 「新建 笔记.md，内容是「明天写代码」」 |
| 读文件 | 打印文件内容 | 「读一下 笔记.md」 |
| 改文件 | 精确替换指定片段 | 「把 笔记.md 里的 明天 改成 今天」 |
| 看目录 | 列出工作目录的文件 | 「列出工作目录的文件」 |
| 拖文件进来 | 文件拖进窗口就直接读，不用打字 | 把 `笔记.md` 拖进窗口 |
| 工作目录外的文件 | 弹一次「允许读取」，只放读、只对本次对话 | 拖 `D:\下载\会议记录.txt` 进窗口 |
| 多会话 | 左侧会话列表，每个会话各记各的上下文，落盘到本地 | `Ctrl+N` 新会话，点列表切换，右键改名/删除 |

## 自研模型（重点）

不依赖任何外部模型，模型是**纯 NumPy 手写实现 + 本机训练**出来的：

- **ShellLM**：decoder-only Transformer，pre-LN、多头自注意力、GELU FFN、权重共享，
  前向和反向传播都是手写的（`shell/model.py`），单一文件约 30 万参数。
- **ShellIntent**：字符 1/2-gram 哈希特征 + 两层感知机，9 个意图类别（`shell/intent.py`）。
- **训练数据**：仓库里的 `data/`（275 条中文对话 + 通用语料），完全离线。
- **推理**：`numpy` 矩阵运算，在 CPU 上直接跑，不需要 GPU、不需要联网。

重新训练（大约 15 分钟，普通笔记本 CPU）：

```bash
python -m shell.train --steps 2200 --batch 24
```

训练脚本会自己构建词表、训练语言模型和意图分类器，产物写到 `models/`。
权重是二进制产物，默认不进仓库；GitHub Actions 在打 EXE 前会用同样的参数重新训练一次，所以下载到的安装包自带权重。

## 会话

左侧是会话列表，每个会话单独保存上下文，互不串台：

- `＋ 新会话` 或 `Ctrl+N`：开一个新会话（标题取你说的第一句话，最多 16 字）。
- 点列表里的任一会话：切过去，聊天记录和给模型的上下文都会跟着换；当前会话左侧有蓝色竖条并加粗。
- `改名` / `删除`：在会话条目上**右键**选，删除会把那个 JSON 文件从磁盘上删掉。
- 会话存在 `~/ShellAgent/sessions/*.json`（一个会话一个文件，纯文本 JSON，可以自己打开看）。
  关掉 `Shell.exe` 再打开，会话原样还在。
- 工作目录是全局的，不跟着会话走：切换会话不会改变文件操作的落点。

## 拖放与目录外文件

从资源管理器把文件拖进窗口就行：

- 文本类文件（`.md` `.txt` `.py` `.json` `.csv` 之类）：直接读全文，最多 2 万字，超了会说明截断。
- 文件夹：把工作目录切到那个文件夹，并提示一句。
- 二进制文件（`.exe` `.png` 等）：跳过，只提示文件名。
- 工作目录外的文件：先弹一个小窗问「允许读取 / 不用了」，同意后**本次对话**不再重复问；
  换会话、清空对话、切换工作目录都会收回授权。写、改、删始终只能落在工作目录里。
- 不想拖也可以打字，直接贴绝对路径（`C:\notes\a.md`），规则完全一样。

拖放依赖 `tkinterdnd2`（Windows 才会装，见 `requirements.txt`）；没装也能正常用，只是拖不进来。
真遇到拖放引起的问题，可以用 `Shell.exe --no-dnd` 或环境变量 `SHELL_NO_DND=1` 直接关掉拖放。

## 直接运行

需要 Python 3.10+：

```bash
pip install -r requirements.txt
python run.py
```

命令行模式（无图形界面）：

```bash
python run.py --cli
python run.py -c "帮我查一下今天的 AI 新闻"
python run.py --stats
```

## 打包成 EXE / 安装包

图标是代码画出来的（`build/make_icon.py`，贝壳形状、上蓝下紫粉），不进仓库，打包前先生成：

```bash
pip install pyinstaller pillow
python build/make_icon.py
```

再打 onedir：

```bash
pyinstaller build/shell.spec --noconfirm
```

产物在 `dist/Shell/`，双击 `Shell.exe` 即可运行（onedir 形式，模型和语料都在 `_internal` 里）。

再做安装包（需要 [Inno Setup 6](https://jrsoftware.org/isinfo.php)，脚本是 `build/installer.iss`）：

```bash
ISCC.exe build/installer.iss /DAppVersion=0.1.0
```

产物是 `dist-installer/Shell-Setup-v0.1.0.exe`：装到 `%LOCALAPPDATA%\Programs\shell`，
**不需要管理员权限**、不弹 UAC；自动建开始菜单项，勾选了就再建一个桌面快捷方式；
装完能从「设置 → 应用」里正常卸载，卸载只删程序目录，不动 `~\ShellAgent\sessions` 里的聊天记录。

不想自己装环境，就直接下 Release：

- `Shell-Setup-v0.1.0.exe` —— 安装包（推荐，平时用这个）
- `Shell-v0.1.0-windows-x64.zip` —— 免安装版（解压双击就跑，绿色）

GitHub Actions 会在 Windows runner 上训练模型、打包 `Shell.exe`，再用 Inno Setup 编出安装包，
两个文件一起发布到 Release（每推一次 `main` 都会重建同一版 v0.1.0）。

## 命令

| 命令 | 作用 |
| --- | --- |
| `/help` | 用法说明 |
| `/model` | 模型信息（参数量、词表、知识库） |
| `/files` | 列出工作目录 |
| `/ws 路径` | 切换工作目录 |
| `/web on|off` | 开关「接不住就自动上网查」（默认开） |
| `/clear` | 清空当前会话的记录 |

## 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `Enter` | 发送 |
| `Shift+Enter` | 换行 |
| `Ctrl+N` | 新会话 |
| `Ctrl+O` | 选一个文件来读（跟拖进来一个效果） |

## 安全边界

- 文件操作被限制在**工作目录**内，`../` 之类越界路径会被直接拒绝。
- 唯一的例外是「读」：你在弹窗里点了「允许读取」，那**一个文件**对本次对话放行；换会话、清空对话、切换工作目录都会收回。写、改、删永远只能落在工作目录里。
- 不执行任意代码（没有 `shell` 命令执行、没有 `eval`）。
- 只读文本类文件，二进制文件不解析。
- 删除操作不会自动执行。

## 已知限制（说实话）

- 模型只有 30 万参数，语料 6000 多字，**不是**通用大模型：能接住常见闲聊，复杂推理和长文写作不行。
- 闲聊分三层：知识库混合检索（TF-IDF 0.7 + 查询二元组覆盖 0.3）命中就直接答；命中不了再走
  `shell/chat_rules.py` 的关键词兜底；最后才让 ShellLM 生成，生成结果要过长度、残句、重复字、
  工具型词汇四道质量闸门，不过关就换成一句老实的兜底话。三层都失手时它会直说「没学会」，不会硬编。
- 意图分类器只有 64 维隐层，容易把「明天考试」误判成搜索、把「我喜欢打游戏」误判成读文件，所以
  `agent.py` 给文件、联网、网页、帮助、身份五类意图都加了证据校验：没有文件名、网址、搜索词这类
  证据就退回闲聊。
- 搜索依赖必应的网页结构；页面改版或网络受限时可能拿不到结果（会自动换备用引擎）。
- 中文分词按字切分，没有做真正的中文分词。

## 界面

按钮、弹窗都是自己画的，跟界面同色，不用 tkinter 默认的方角灰底：

- 圆角按钮（`shell/widgets.py` 的 `PillButton`），有普通 / 悬停 / 按下 / 禁用四种状态；
  主按钮是蓝色，次要按钮是低调的深灰，删除类按钮是红的。
- 弹窗（`ShellDialog`）是深色小面板，带标题、输入框、`取消 / 确定` 两个圆角按钮，
  Esc 关掉、Enter 确认，可以拖标题栏移动。
- 你说的话是右对齐的圆角气泡（`bubble_canvas`），宽度跟着文字走、最多占一行 74%，长文本自动换行，
  窗口拉大拉小会重新排版。
- 会话操作放在右键菜单里（`ContextMenu`），点外面或按 Esc 关掉。
- 稳定性：拖放进来的文件不在回调里就地处理（延后 10ms，避免卡死拖放循环）；同一时刻只允许一个自绘弹窗
  `grab_set`，第二个会立刻让位；回调异常不再静默，写日志并弹窗说明；主线程停滞 12 秒会把所有线程栈
  落到 `~/ShellAgent/hang_YYYYmmdd_HHMMSS.txt`。

## 图标

图标是**用代码画**的，不是图片素材：`build/make_icon.py` 用 Pillow 按几何图形超采样绘制，
一颗贝壳（对应软件名 shell），上半亮蓝、下半过渡到紫粉，配上深色圆角底，导出 16–256 七个尺寸的 `.ico`。

二进制不进仓库（`.gitignore` 里排掉了 `assets/shell.ico`），构建前跑一次脚本现场生成；
改颜色只要改脚本顶部的 `STOPS`，改形状改 `LOBE`（波浪数）/ `HALF`（扇形半角）/ `RX`、`RY`。

## 目录结构

```
shell-agent/
├── run.py                  入口
├── shell/
│   ├── model.py            ShellLM（NumPy Transformer，手写反向传播）
│   ├── tokenizer.py        字符级分词
│   ├── intent.py           ShellIntent 意图分类器
│   ├── knowledge.py        知识库混合检索（TF-IDF + 二元组覆盖）
│   ├── chat_rules.py       闲聊关键词兜底（20 类话题）
│   ├── train.py            训练脚本
│   ├── agent.py            agent 入口（__init__ + chat，其余能力靠 mixin 拼）
│   ├── state.py            加载模型、会话状态、工作目录
│   ├── routing.py          意图判断（带证据校验）+ 分发到工具
│   ├── chatops.py          闲聊四层兜底 + 生成质量闸门
│   ├── webops.py           搜索 / 打开正文 / 上网查并摘结论
│   ├── fileops.py          工作目录内的建 / 读 / 改 / 列
│   ├── fileaccess.py       目录外文件的「读」授权、拖进来的入口
│   ├── helpops.py          身份、帮助、/ 命令
│   ├── summarize.py        纯统计摘要（切句 / 打分 / 去重 / 域名收敛）
│   ├── nlu.py              正则与「一句话拆成参数」
│   ├── prompts.py          自我介绍、帮助文案、新建文件骨架
│   ├── types.py            Step / Reply
│   ├── sessions.py         会话存取（一个会话一个 JSON 文件）
│   ├── dropfiles.py        拖放路径解析、判断文件在不在工作目录里
│   ├── tools/web.py        搜索 + 网页正文抽取
│   ├── tools/files.py      工作目录文件读写改
│   ├── gui.py              tkinter 界面（左侧会话列表）
│   ├── widgets.py          自绘圆角按钮、气泡、右键菜单、深色对话框
│   └── cli.py              命令行
├── data/                   训练语料
├── models/                 训练产物（权重 + 词表）
├── assets/shell.ico        应用图标（生成物，不进仓库；exe 和安装包共用）
├── build/shell.spec        PyInstaller 配置
├── build/make_icon.py      用 Pillow 画图标 → assets/shell.ico（贝壳：上蓝下紫粉）
├── build/installer.iss     Inno Setup 安装包脚本
└── .github/workflows/      Windows 自动打包 + 发布 Release
```

## 版本

版本号停在 **0.1.0**，后面的改动都算小修小改，只更新这一个包：

| 版本 | 内容 |
| --- | --- |
| v0.1.0（小修） | 稳定性：拖放回调改延后处理、弹窗不再叠 grab、异常写 `~/ShellAgent/error.log`、主线程停滞 12s 自动 dump 线程栈（`hang_*.txt`）；能力：知识库接不住的知识性问题自动上网查并给结论（`/web on\|off`）、「读第1条」读回原文；入口：底部新增「选文件」按钮，`--no-dnd` / `SHELL_NO_DND=1` 可关拖放；文档：README + 官网（GitHub Pages，`docs/`） |
| v0.1.0 | 自研模型（闲聊）+ 联网查资料 + 网页正文抽取 + 文件读写改 + 多会话（会话列表、切换、右键改名/删除，落盘到 `~/ShellAgent/sessions/`）；界面小修：自绘圆角按钮与深色弹窗、消息气泡、会话条目两行带时间、输入框提示文字；打包小修：贝壳图标、Inno Setup 安装包（免安装 zip 仍保留）；功能小修：文件拖进窗口直接读、工作目录外的单文件可点一次「允许读取」（只放读、只对本次对话），另有 `Ctrl+O` 选文件作等价入口 |

下载统一走 [releases/latest](https://github.com/yueling0712/shell-agent/releases/latest)，历史包不再保留。

## 协议

MIT
