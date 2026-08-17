import json
import typstpy
import typst
import argparse
import os
import fitz
import requests
import dotenv
import sys
import time
import shutil
import math
from bs4 import BeautifulSoup, Comment
from PIL import Image

dotenv.load_dotenv()

CACHE_DIR = ".cache"
OCR_RESULT_DIR = ".ocr_result"
TOKEN = os.getenv("TOKEN")
FONT_SCALLING_FACTOR = 1.15
OCR_JOB_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
DEBUG = True
USE_CACHE = True
FILENAME = None

FONT_SIZE_LIST = []

def most_common_font_size():
    return max(FONT_SIZE_LIST, key=lambda x: x[1])[0]

def ocr(page_index):
    """
    OCR the page and save the result to the temporary directory.
    """
    if os.path.exists(os.path.join(OCR_RESULT_DIR, f"page_{page_index}.json")) and USE_CACHE:
        return
    model = "PP-StructureV3"
    headers = {"Authorization": f"bearer {TOKEN}"}
    optional_payload = {
        "markdownIgnoreLabels": [
            "header",
            "header_image",
            "footer",
            "footer_image",
            "number",
            "footnote",
            "aside_text"
        ],
        "useChartRecognition": False,
        "useRegionDetection": True,
        "useDocOrientationClassify": False,
        "useDocUnwarping": False,
        "useTextlineOrientation": False,
        "useSealRecognition": True,
        "useFormulaRecognition": True,
        "useTableRecognition": True,
        "layoutThreshold": 0.5,
        "layoutNms": True,
        "layoutUnclipRatio": 1,
        "textDetLimitType": "min",
        "textDetLimitSideLen": 64,
        "textDetThresh": 0.3,
        "textDetBoxThresh": 0.6,
        "textDetUnclipRatio": 1.5,
        "textRecScoreThresh": 0,
        "sealDetLimitType": "min",
        "sealDetLimitSideLen": 736,
        "sealDetThresh": 0.2,
        "sealDetBoxThresh": 0.6,
        "sealDetUnclipRatio": 0.5,
        "sealRecScoreThresh": 0,
        "useTableOrientationClassify": True,
        "useOcrResultsWithTableCells": True,
        "useE2eWiredTableRecModel": False,
        "useE2eWirelessTableRecModel": False,
        "useWiredTableCellsTransToHtml": False,
        "useWirelessTableCellsTransToHtml": False,
        "parseLanguage": "default"
    }
    data = {
        "model": model,
        "optionalPayload": json.dumps(optional_payload)
    }
    with open(os.path.join(CACHE_DIR, f"{FILENAME}_page_{page_index}.png"), "rb") as f:
        files = {"file": f}
        job_response = requests.post(OCR_JOB_URL, headers=headers, data=data, files=files, timeout=10)
    jobId = job_response.json()["data"]["jobId"]
    jsonl_url = ""
    print(f"Waiting for OCR job(page {page_index}) to complete...")
    while True:
        job_result_response = requests.get(f"{OCR_JOB_URL}/{jobId}", headers=headers, timeout=10)
        state = job_result_response.json()["data"]["state"]
        if state == 'pending' or state == 'running':
            pass
        elif state == 'done':
            jsonl_url = job_result_response.json()['data']['resultUrl']['jsonUrl']
            break
        else:
            error_msg = job_result_response.json()['data']['errorMsg']
            print(f"Job failed, failure reason：{error_msg}")
            sys.exit(1)
        time.sleep(5)
    if jsonl_url:
        jsonl_response = requests.get(jsonl_url, timeout=10)
        result = jsonl_response.json()
        json.dump(
            result["result"],
            open(os.path.join(OCR_RESULT_DIR, f"{FILENAME}_page_{page_index}.json"), "w", encoding="utf-8"),
            indent=4,
        )

def overlap(x1, y1, x2, y2, x1a, y1a, x2a, y2a):
    """
    Calculate the overlap area of two rectangles.
    """
    # 矩形1: 标准化坐标 (左下, 右上)
    r1_x1, r1_y1 = min(x1, x2), min(y1, y2)
    r1_x2, r1_y2 = max(x1, x2), max(y1, y2)

    # 矩形2: 标准化坐标
    r2_x1, r2_y1 = min(x1a, x2a), min(y1a, y2a)
    r2_x2, r2_y2 = max(x1a, x2a), max(y1a, y2a)

    # 面积
    area1 = (r1_x2 - r1_x1) * (r1_y2 - r1_y1)
    area2 = (r2_x2 - r2_x1) * (r2_y2 - r2_y1)

    # 重叠区域
    ox1 = max(r1_x1, r2_x1)
    oy1 = max(r1_y1, r2_y1)
    ox2 = min(r1_x2, r2_x2)
    oy2 = min(r1_y2, r2_y2)

    # 判断是否真的有重叠
    if ox1 < ox2 and oy1 < oy2:
        overlap_area = (ox2 - ox1) * (oy2 - oy1)
    else:
        overlap_area = 0.0

    return (area1, overlap_area, area2)

def parse_content(element, content_type):
    page_w = element["x2"] - element["x1"]
    page_h = element["y2"] - element["y1"]
    rotate = bool(element.get("rotate"))
    if rotate:
        width, height = page_h, page_w
        children = [
            {
                "x1": c["y1"], "y1": c["x1"],
                "x2": c["y2"], "y2": c["x2"],
            }
            for c in element["children"]
        ]
    else:
        width, height = page_w, page_h
        children = element["children"]

    lines = len(children)
    avg_line_height = 0
    for child in children:
        avg_line_height += (child["y2"] - child["y1"]) / lines
    avg_line_height = min(avg_line_height, height) if lines else height
    avg_line_height = avg_line_height / FONT_SCALLING_FACTOR

    content = ""
    match content_type:
        case "text":
            font_size_found = False
            for font_size in FONT_SIZE_LIST:
                size = font_size[0]
                if size > 0 and math.fabs((size - avg_line_height) / size) < 0.15:
                    font_size[0] = (size * font_size[1] + avg_line_height) / (font_size[1] + 1)
                    font_size[1] += 1
                    font_size_found = True
                    break

            if not font_size_found:
                FONT_SIZE_LIST.append([avg_line_height, 1])

            # calculate rows
            rows = 0
            last_top_coord = float('inf')
            top_coord_list = [a["y1"] for a in children]
            sorted_top_coord_list = sorted(top_coord_list)[::-1]
            for top_coord in sorted_top_coord_list:
                if top_coord - last_top_coord > avg_line_height * 0.6:
                    rows += 1
                    last_top_coord = top_coord
            leading = (height - avg_line_height * rows) / (rows - 1) if rows > 1 else 0

            content = f"""{{
  set text(size: {avg_line_height}pt, top-edge: "ascender", bottom-edge: "descender")
  set par(leading: {leading}pt, justify: true)
  cmarker.render(``` {element["content"]} ```, math: mitex)
}}"""
        case "formula":
            content = typstpy.std.text(f"""#mitex(`{element["content"]}`)""",
                size=f"{most_common_font_size()}pt",
            )
        case "table":
            soup = BeautifulSoup(element["content"], "html.parser")
            for row in soup.find_all('tr'):
                for cell in row.find_all(['th', 'td']):
                    cell_content = cell.get_text(strip=True)
                    cell.clear()
                    dolar_places = []
                    for i, char in enumerate(cell_content):
                        if char == '$':
                            dolar_places.append(i)
                    if len(dolar_places) % 2 != 0:
                        dolar_places.pop()
                    start = 0
                    for i, place in enumerate(dolar_places, start=1):
                        if i % 2 == 0:
                            cell.append(Comment(f"raw-typst #mi(`{cell_content[start:place]}`)"))
                        else:
                            cell.append(cell_content[start:place])
                        start = place + 1
                    cell.append(cell_content[start:len(cell_content)])
            content = typstpy.std.text(
                f"#cmarker.render(``` {soup.prettify()} ```, math: mitex, scope: (mi: mi, mitex: mitex))",
                size=f"{avg_line_height}pt",
            )
        case "image":
            img = Image.open(os.path.join(CACHE_DIR, f"{FILENAME}_page_{element['page_index']}.png"))
            image_name = f"{FILENAME}_image_{element['page_index']}_{element['id']}.png"
            img.crop((element["x1"] - 1, element["y1"] - 1, element["x2"] + 1, element["y2"] + 1)).save(
                os.path.join(CACHE_DIR, image_name)
            )
            content = typstpy.std.image(f'"{image_name}"', width="100%", height="100%")

    boxed = typstpy.std.box(content, width=f"{width}pt", height=f"{height}pt")
    if rotate:
        return typstpy.std.rotate(boxed, "90deg", reflow=True)
    return boxed

def parse_page(page_index):
    json_content = json.load(
        open(os.path.join(OCR_RESULT_DIR, f"{FILENAME}_page_{page_index}.json"), 'r', encoding='utf-8')
    )
    layout_info = json_content["layoutParsingResults"][0]["prunedResult"]
    ocr_info = json_content["ocrResults"][0]

    width = layout_info["width"]
    height = layout_info["height"]

    typst_content = ""
    elements = layout_info["parsing_res_list"]
    element_tree = []
    for element in elements:
        x1, y1, x2, y2 = element["block_bbox"]
        element_tree.append({
            "type": element["block_label"],
            "content": element["block_content"],
            "x1": int(x1),
            "y1": int(y1),
            "x2": int(x2),
            "y2": int(y2),
            "id": element["block_id"],
            "page_index": page_index,
            "children": [],
            "rotate": False
        })
    ocr_content = ocr_info["prunedResult"]
    for box in ocr_content["rec_boxes"]:
        x1, y1, x2, y2 = map(int, box)
        line_width = max(x2 - x1, 1)
        line_height = y2 - y1
        line_vertical = line_height / line_width > 2
        for element in element_tree:
            area1, overlap_area, area2 = overlap(
                element["x1"], element["y1"], element["x2"], element["y2"], x1, y1, x2, y2
            )
            if min(area1, area2) > 0 and overlap_area / min(area1, area2) > 0.5:
                element["children"].append({
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "vertical": line_vertical,
                })

    for element in element_tree:
        vert_kids = sum(1 for c in element["children"] if c.get("vertical"))
        element["rotate"] = len(element["children"]) > 0 and vert_kids / len(element["children"]) > 0.5


    for element in element_tree:
        parsed_result = None
        match element["type"]:
            case "text" | "header" | "footer" | "paragraph_title" |\
                 "figure_title" | "vision_footnote" | "doc_title" |\
                 "footnote" | "number" | "abstract" | "aside_text"|\
                 "reference":
                parsed_result = parse_content(element, "text")
            case "formula" | "formula_number":
                parsed_result = parse_content(element, "formula")
            case "table":
                parsed_result = parse_content(element, "table")
            case "chart" | "image":
                parsed_result = parse_content(element, "image")
            case _:
                print(f"Unknown element type: {element['type']}")
                parsed_result = typstpy.std.rect(
                    width=f"{element['x2'] - element['x1']}pt",
                    height=f"{element['y2'] - element['y1']}pt"
                )
        typst_content += f"{typstpy.std.place(
            f"[{parsed_result}]",
            dx=f"{element['x1']}pt",
            dy=f"{element['y1']}pt"
        )}\n"


    return typstpy.std.page(f"""[
{typst_content}
]""",
        width=f"{width}pt", height=f"{height}pt", margin="0pt"
    )


def render(input_file, page_index):
    page = input_file.load_page(page_index - 1)
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
    pix.save(os.path.join(CACHE_DIR, f"{FILENAME}_page_{page_index}.png"))

def parse_range_str(range_str):
    if range_str is None:
        return None
    targets = []
    for item in range_str.split(","):
        if "-" in item:
            start, end = item.split("-")
            targets.extend(range(int(start), int(end) + 1))
        else:
            targets.append(int(item))
    return targets

def main(output_file_path, range_str):
    pages_to_parse = parse_range_str(range_str)
    if not os.path.exists(CACHE_DIR):
        os.makedirs(CACHE_DIR)
    if not os.path.exists(OCR_RESULT_DIR):
        os.makedirs(OCR_RESULT_DIR)
    input_file = fitz.open(f"{FILENAME}.pdf")
    page_count = input_file.page_count
    output_file = fitz.open()
    template_file = open("template.typ", "r", encoding="utf-8")
    template_content = template_file.read()
    for i in range(1, page_count + 1):
        if pages_to_parse is not None and i not in pages_to_parse:
            continue
        print(f"Processing page {i}")
        render(input_file, i)
        ocr(i)
        typst_content = f"{template_content}\n{parse_page(i)}"
        with open(os.path.join(CACHE_DIR, f"{FILENAME}_page_{i}.typ"), 'w', encoding='utf-8') as f:
            f.write(typst_content)
        typst.compile(
            os.path.join(CACHE_DIR, f"{FILENAME}_page_{i}.typ"),
            output=os.path.join(CACHE_DIR, f"{FILENAME}_page_{i}.pdf")
        )
        output_file.insert_pdf(fitz.open(os.path.join(CACHE_DIR, f"{FILENAME}_page_{i}.pdf")))
    output_file.save(output_file_path)
    output_file.close()
    if not DEBUG:
        shutil.rmtree(CACHE_DIR)

def print_info():
    print(f"PDF rebuild tool by @secretqsan")

if __name__ == "__main__":
    print_info()
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, required=True)
    parser.add_argument("--output", type=str, required=True)
    parser.add_argument("--range", type=str, default=None)
    parser.add_argument("--debug", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--use-cache", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--font-scaling-factor", type=float, default=1.15)
    args = parser.parse_args()

    DEBUG = args.debug
    USE_CACHE = args.use_cache
    FONT_SCALLING_FACTOR = args.font_scaling_factor

    FILENAME, _ = os.path.splitext(os.path.basename(args.input))
    main(args.output, args.range)
