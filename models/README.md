# models/

这个目录放的是**训练产物**，默认不提交进仓库（权重是二进制，每次由本机或 CI 训练生成）：

```
python -m shell.train --steps 2200 --batch 24
```

生成的文件：

- `shelllm.npz` —— ShellLM 语言模型权重（自研 Transformer，约 30 万参数）
- `vocab.json` —— 字符级词表
- `intent.npz` —— ShellIntent 意图分类器

发布用的 EXE 在 GitHub Actions 里训练并打包，所以下载到的安装包里已经带好权重，开箱即用。
