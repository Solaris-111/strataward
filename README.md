# StrataWard 野外地质工作台

StrataWard 是面向野外地质实习与勘探的电脑端 Web 工作台，支持本地模型运行，也适合偶尔联网的工作环境。

野外记录常分散在照片、路线文件和参考资料里，行前准备与返程整理都需要反复查找。本项目把照片整理、资料问答、路线预习和风险标记放在同一个工作台中。模型在本地运行；在线底图等外部资源仍可能需要网络。当前仓库提供一个可操作的 Web Demo，以及四个可独立运行的最小验证脚本。

## 功能模块

| 模块 | 功能 |
| --- | --- |
| 照片野簿 | 上传照片，读取其中已有的 EXIF GPS 坐标，生成野簿。 |
| 知识库问答 | 基于检索增强生成（RAG）回答问题，并附上参考资料引用。 |
| 路线预习 | 导入奥维导出的 KML/KMZ 文件，在地图上查看路线，辅助行前预习。 |
| 风险标记 | 上传并众包共享危险点标��，不提供真实 SOS 或救援联动。 |

## 快速开始

以下命令均从仓库根目录开始执行。

### 运行 Web Demo

```bash
cd demo
pip install -r requirements.txt
python app.py
```

启动后，在浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。如需使用本地模型，请安装并启动 Ollama，准备 `qwen2.5:7b` 和 `nomic-embed-text`。模型首次下载、加载在线底图等操作可能需要网络。

### 运行最小验证脚本

四个脚本均只依赖 Python 标准库。按需选择一行执行：

```bash
(cd mvp && python main.py)         # 照片野簿
(cd mvp/rag && python main.py)     # 知识库问答
(cd mvp/route && python main.py)   # 路线预习
(cd mvp/safety && python main.py)  # 风险标记
```

以上写法适用于 Bash 等 Shell。在 PowerShell 或 CMD 中，先用 `cd` 进入对应目录，再运行 `python main.py`。

## 目录结构

```text
.
├── demo/                   # FastAPI + 单文件 HTML + MapLibre Web Demo
│   ├── app.py
│   └── requirements.txt
├── mvp/                    # 四个模块的最小验证脚本
│   ├── main.py             # 照片野簿
│   ├── rag/
│   ├── route/
│   └── safety/
├── data/                   # 公开数据源说明与示例资料
│   ├── SOURCES.md          # 数据源与许可清单
│   ├── rag/                # RAG 示例资料
│   └── routes/             # 示意 KML
├── LICENSE
└── .gitignore
```

## 技术栈

- **前端：** Demo 使用原生 HTML 和 MapLibre GL JS；Vue 是后续演进方向。
- **后端：** FastAPI + SQLite。
- **本地 AI：** Ollama，使用 `qwen2.5:7b` 生成回答、`nomic-embed-text` 生成向量。
- **RAG 检索：** FAISS 向量检索 + SQLite FTS5 全文检索。

## 数据与许可

- 项目代码采用 MIT 许可证，详见 [LICENSE](LICENSE)。
- 所有示例数据均标注「示例数据非真实实测」。数据来源及相关许可见 [data/SOURCES.md](data/SOURCES.md)。
- OpenStreetMap（OSM）等第三方数据保留各自的许可和署名要求，不随项目代码以 MIT 许可证重新授权。

## 免责声明

示例数据非真实实测，不应用于实际导航、地质判断或安全决策。众包危险标记可能不完整或过时，不能替代现场核查。项目不发送真实求救信号，也不联系救援机构；遇到紧急情况，请使用当地官方求救渠道。