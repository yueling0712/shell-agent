# shell（shell agent）

一个**完全本地运行**的 AI agent：模型是自己从零训练的小型语言模型，不调用 OpenAI、Claude、豆包或任何在线大模型；闲聊用本地模型生成，查资料和改文件用内置工具完成。

```
┌──────────────────────────────────────────────┐
│  shell.exe（tkinter 界面 / CLI）              │
│    ├── ShellIntent  自研意图分类器（9 类）    │
│    ├── ShellLM      自研小型 Transformer     │
│    ├── 本地知识库   112 条对话的 TF-IDF 检索  │
│    └── 工具层       联网搜索 / 网页抽取 / 文件│
└──────────────────────────────────────────────┘
```

## 它到底能干什么

| 能力 | 说明 | 例子 |
| --- | --- | --- |
| 闲聊 | 由本地 ShellLM 生成，不上网 | 「今天有点累」「讲个笑话」 |
| 联网查资料 | 必应搜索 + 结果摘要，失败自动换引擎 | 「帮我查一下 Python 的 asyncio 怎么用」 |
| 读网页 | 贴链接即可抽取正文 | 「看看 https://example.com 写了什么」 |
| 新建文件 | 在工作目录里建文件并写入内容 | 「新建 笔记.md，内容是「明天写代码」」 |
| 读文件 | 打印文件内容 | 「读一下 笔记.md」 |
| 改文件 | 精确替换指定片段 | 「把 笔记.md 里的 明天 改成 今天」 |
| 看目录 | 列出工作目录的文件 | 「列出工作目录的文件」 |

## 自研模型（重点）

不依赖任何外部模型，模型是**纯 NumPy 手写实现 + 本机训练**出来的：

- **ShellLM**：decoder-only Transformer，pre-LN、多头自注意力、GELU FFN、权重共享，
  前向和反向传播都是手写的（`shell/model.py`），单一文件约 30 万参数。
- **ShellIntent**：字符 1/2-gram 哈希特征 + 两层感知机，9 个意图类别（`shell/intent.py`）。
- **训练数据**：仓库里的 `data/`（112 条中文对话 + 通用语料），完全离线。
- **推理**：`numpy` 矩阵运算，在 CPU 上直接跑，不需要 GPU、不需要联网。

重新训练（大约 15 分钟，普通笔记本 CPU）：

```bash
python -m shell.train --steps 2200 --batch 24
```

训练脚本会自己构建词表、训练语言模型和意图分类器，产物写到 `models/`。
权重是二进制产物，默认不进仓库；GitHub Actions 在打 EXE 前会用同样的参数重新训练一次，所以下载到的安装包自带权重。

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

## 打包成 EXE

```bash
pip install pyinstaller
pyinstaller build/shell.spec --noconfirm
```

产物在 `dist/Shell/`，双击 `Shell.exe` 即可运行（onedir 形式，模型和语料都在 `_internal` 里）。

不想自己装环境，就直接下 Release 里的压缩包：GitHub Actions 会在 Windows runner 上训练模型、
打包 `Shell.exe` 并发布到 Release（每推一次 `main`、或推 `v*` tag 都会重建）。

## 命令

| 命令 | 作用 |
| --- | --- |
| `/help` | 用法说明 |
| `/model` | 模型信息（参数量、词表、知识库） |
| `/files` | 列出工作目录 |
| `/ws 路径` | 切换工作目录 |
| `/clear` | 清空对话 |

## 安全边界

- 文件操作被限制在**工作目录**内，`../` 之类越界路径会被直接拒绝。
- 不执行任意代码（没有 `shell` 命令执行、没有 `eval`）。
- 只读文本类文件，二进制文件不解析。
- 删除操作不会自动执行。

## 已知限制（说实话）

- 模型只有 30 万参数，语料 6000 多字，**不是**通用大模型：能接住常见闲聊，复杂推理和长文写作不行。
- 闲聊走「本地模型生成 → 知识库检索兜底」两条路，答案质量以短句为主。
- 搜索依赖必应的网页结构；页面改版或网络受限时可能拿不到结果（会自动换备用引擎）。
- 中文分词按字切分，没有做真正的中文分词。

## 目录结构

```
shell-agent/
├── run.py                  入口
├── shell/
│   ├── model.py            ShellLM（NumPy Transformer，手写反向传播）
│   ├── tokenizer.py        字符级分词
│   ├── intent.py           ShellIntent 意图分类器
│   ├── knowledge.py        TF-IDF 知识库检索
│   ├── train.py            训练脚本
│   ├── agent.py            agent 编排（意图 → 工具 / 闲聊）
│   ├── tools/web.py        搜索 + 网页正文抽取
│   ├── tools/files.py      工作目录文件读写改
│   ├── gui.py              tkinter 界面
│   └── cli.py              命令行
├── data/                   训练语料
├── models/                 训练产物（权重 + 词表）
├── build/shell.spec        PyInstaller 配置
└── .github/workflows/      Windows 自动打包 + 发布 Release
```

## 协议

MIT
