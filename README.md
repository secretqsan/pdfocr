# pdfOCR

将扫描版 / 图片型 PDF 通过 PaddleOCR 云端识别后，用 Typst 重建为可编辑、可检索的 PDF。支持文本、公式、表格与图片区域。

## 工作流程

1. 用 PyMuPDF 将 PDF 逐页渲染为图片
2. 调用 [PaddleOCR 云端 API](https://paddleocr.aistudio-app.com)（`PP-StructureV3`）进行版面分析与 OCR
3. 将识别结果转为 Typst 源码（文本 / 公式 / 表格 / 图片）
4. 编译 Typst 并合并为输出 PDF

## 环境要求

- Python 3.10+
- [Typst](https://typst.app/)（`typst` Python 包会调用本地 Typst；首次编译会自动拉取 `@preview/cmarker`、`@preview/mitex`）
- PaddleOCR AI Studio 的 API Token

## 安装

```bash
pip install -r requirements.txt
```

在项目根目录创建 `.env`：

```env
TOKEN=你的_PaddleOCR_Bearer_Token
```

## 用法

```bash
python parse.py --input test.pdf --output res.pdf
```

### 参数

| 参数 | 说明 | 默认 |
|------|------|------|
| `--input` | 输入 PDF 路径 | 必填 |
| `--output` | 输出 PDF 路径 | 必填 |
| `--range` | 只处理指定页，格式 `起始-结束`（页码从 1 开始），如 `1-5` | 全部页 |
| `--debug` / `--no-debug` | 保留 `.cache` 中间文件（页面图片、`.typ`、单页 PDF） | 关闭 |
| `--use-cache` / `--no-use-cache` | 复用 `ocr_result/` 中已有 OCR JSON，跳过重复请求 | 开启 |
| `--font-scaling-factor` | 字号缩放系数，用于微调重建文字大小 | `1.15` |

### 示例

```bash
# 只处理第 2–4 页，并保留调试缓存
python parse.py --input test.pdf --output res.pdf --range 2-4 --debug

# 强制重新 OCR（忽略本地缓存）
python parse.py --input test.pdf --output res.pdf --no-use-cache
```

## 输出与缓存目录

| 路径 | 说明 |
|------|------|
| `ocr_result/page_*.json` | 每页 OCR 结构化结果（可复用） |
| `.cache/` | 渲染图、Typst 源码、裁剪图片、单页 PDF（`--debug` 时保留） |
