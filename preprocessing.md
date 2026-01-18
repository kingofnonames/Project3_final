# Quy Trình Tiền Xử Lý Dữ Liệu (Data Preprocessing Pipeline)

## Tổng Quan Chung

Quy trình tiền xử lý dữ liệu được thiết kế để chuyển đổi tài liệu pháp lý (Luật Việt Nam) từ định dạng HTML thô thành một cấu trúc dữ liệu đồ thị có tổ chức, bao gồm các nút (nodes) và mối quan hệ (relationships) phục vụ cho RAG (Retrieval Augmented Generation) và phân tích ngữ nghĩa.

## Các Bước Tiền Xử Lý

### 1. Trích Xuất Văn Bản từ HTML

**Mục đích**: Chuyển đổi HTML thô thành các đoạn văn bản sạch

**Quá trình**:

- Sử dụng BeautifulSoup để phân tích HTML
- Trích xuất tất cả các thẻ `<p>` từ file HTML
- Loại bỏ khoảng trắng thừa và dòng trống
- Giữ nguyên các ký tự đặc biệt tiếng Việt

**Input**: `quochoi_full.html`
**Output**: Danh sách các chuỗi văn bản sạch (`texts`)

```python
soup = BeautifulSoup(html_content, 'html.parser')
p_tags = soup.find_all(['p'])
texts = [p.getText().strip() for p in p_tags if p.getText().strip()]
```

---

### 2. Nhận Dạng Cấu Trúc Phân Cấp (Hierarchical Structure Recognition)

**Mục đích**: Xác định các mức độ tổ chức của tài liệu pháp lý tiếng Việt

**Các mức độ được nhận diện** (theo thứ tự phân cấp):

1. **Phần (Part)**: Cấp cao nhất - `Phần thứ ...`
2. **Chương (Chapter)**: `Chương I/II/III...`
3. **Mục (Section)**: `Mục 1/2/3...`
4. **Điều (Article)**: `Điều 1/2/3/4a...`
5. **Khoản (Clause)**: `1./2./3a.` hoặc `Khoản 1.`
6. **Điểm (Point)**: `a)/b)/c)...`
7. **Sửa Đổi và Bổ Sung (Amendment)**: `[1]/[2]/[3a]...`

**Thuật toán nhận diện**:

- Sử dụng các regex pattern được định nghĩa trong `PATTERNS` và `patterns`
- Duyệt qua từng dòng văn bản và so khớp với pattern
- Ghi lại chỉ mục (index) của các dòng khớp

```python
patterns = {
    "parts": r"^\s*Phần\s+thứ\s+[a-zA-ZÀ-Ỹà-ỹ]+",
    "chapters": r"^\s*Chương\s+[IVXLCDM]+",
    "sections": r"^\s*Mục\s+\d+",
    "articles": r"^\s*Điều\s+\d+[a-z]?",
    "clauses": r"^\s*\d+[a-z]?\.",
    "points": r"^\s*[a-z]\)",
    "amend_supplement": r"^\s*\[\d+\]"
}
```

**Kết quả**: 7 danh sách chỉ mục:

- `index_parts`, `index_chapters`, `index_sections`
- `index_articles`, `index_clauses`, `index_points`
- `index_amend_supplement`

---

### 3. Xác Định Giới Hạn Dữ Liệu

**Mục đích**: Tách dữ liệu chính (trước sửa đổi) từ phần sửa đổi bổ sung

**Thuật toán**:

- Tìm vị trí của sửa đổi bổ sung đầu tiên: `boundary = index_amend_supplement[0]`
- Lọc các chỉ mục không vượt quá giới hạn này
- Đảm bảo các cấp độ dưới chỉ chứa phần tử nằm trong phần nội dung chính

```python
boundary = index_amend_supplement[0]
index_articles = valid_index(index_articles, boundary)
index_clauses = valid_index(index_clauses, boundary)
index_points = valid_index(index_points, boundary)
```

---

### 4. Khám Phá Mối Quan Hệ Cha-Con (Parent-Child Relationship Discovery)

**Mục đích**: Xây dựng cấu trúc phân cấp bằng cách liên kết các cấp độ

**Thuật toán: `find_first_child()` & `group_children()`**

**a) `find_first_child(parent_indexes, child_indexes)`**

- Sử dụng **binary search** (`bisect_left`) để tìm con đầu tiên của mỗi cha
- Đối với mỗi chỉ mục cha, tìm chỉ mục con nhỏ nhất lớn hơn nó
- Đảm bảo con nằm trong phạm vi của cha hiện tại (không vượt sang cha tiếp theo)

```python
def find_first_child(parent_indexes, child_indexes):
    result = [None] * len(parent_indexes)
    for i, p_idx in enumerate(parent_indexes):
        ci = bisect_left(child_indexes, p_idx + 1)  # Tìm con đầu tiên
        if ci < len(child_indexes) and (i == len(parent_indexes) - 1 or
                                        child_indexes[ci] < parent_indexes[i + 1]):
            result[i] = (child_indexes[ci], ci)
    return result
```

**b) `group_children(parent_indexes, child_indexes, texts, boundary)`**

- Nhóm các con lại với cha của chúng
- Sử dụng **smart title extraction** để lấy tiêu đề: nếu có dòng tiếp theo không phải header thì ghép lại

```python
def group_children(parent_indexes, child_indexes, texts, boundary):
    out = defaultdict(list)
    for i, p_idx in enumerate(parent_indexes):
        key = get_smart_title(texts, p_idx, boundary)  # Trích tiêu đề thông minh
        next_parent = parent_indexes[i+1] if i < len(parent_indexes)-1 else float('inf')

        for c_idx in child_indexes:
            if p_idx < c_idx < next_parent:
                out[key].append({
                    "index": c_idx,
                    "text": get_smart_title(texts, c_idx, boundary)
                })
    return out
```

**c) `get_smart_title()` - Thuật toán Trích Xuất Tiêu Đề Thông Minh**

- Nếu dòng tiếp theo không phải header thì ghép nó với header hiện tại bằng dấu `: ` hoặc `—`
- Giúp giữ được toàn bộ nội dung mô tả của cấp độ

```python
def get_smart_title(texts, start_idx, boundary):
    out = [texts[start_idx]]
    i = start_idx + 1
    while i < boundary and i < len(texts):
        line = texts[i]
        if not is_title_line(line):  # Nếu không phải header
            break
        out.append(line)
        i += 1
    final_title = (out[0] + ": " + " — ".join(out[1:])) if len(out) > 1 else out[0]
    return final_title
```

**Kết quả**: 6 cấu trúc cha-con:

- `parts_chapters`, `parts_articles`
- `chapters_sections`, `chapters_articles`
- `sections_articles`
- `articles_clauses`, `clauses_points`

---

### 5. Lọc Quan Hệ Cha-Con Trực Tiếp (Direct Dependency Filtering)

**Mục đích**: Loại bỏ các mối quan hệ dư thừa để tránh cây phân cấp bị xáo trộn

**Vấn đề**:

- Một Điều (Article) có thể được gán vào Phần (Part), Chương (Chapter), hoặc Mục (Section)
- Không nên có mối quan hệ trực tiếp từ Part → Article nếu Article đã nằm trong một Section

**Thuật toán: `filter_direct_article_dependencies()`**

```python
def filter_direct_article_dependencies(
    parts_articles_indexes,
    chapters_articles_indexes,
    sections_articles_indexes,
):
    # Tìm tất cả các Article trong Section
    articles_in_sections = set()
    for lst in sections_articles_indexes.values():
        articles_in_sections.update(lst)

    # Tìm tất cả các Article trong Chapter
    articles_in_chapters = set()
    for lst in chapters_articles_indexes.values():
        articles_in_chapters.update(lst)

    # Giữ chỉ các Article trực tiếp trong Chapter (không có trong Section)
    direct_chapter_articles = {}
    for ch_key, article_keys in chapters_articles_indexes.items():
        direct = [a for a in article_keys if a not in articles_in_sections]
        if direct:
            direct_chapter_articles[ch_key] = direct

    # Giữ chỉ các Article trực tiếp trong Part
    direct_part_articles = {}
    for part_key, article_keys in parts_articles_indexes.items():
        direct = [a for a in article_keys
                  if a not in articles_in_chapters and a not in articles_in_sections]
        if direct:
            direct_part_articles[part_key] = direct

    return direct_part_articles, direct_chapter_articles
```

**Kết quả**: Hai từ điển chứa chỉ các mối quan hệ trực tiếp:

- `parts_articles_indexes_filtered`
- `chapters_articles_indexes_filtered`

---

### 6. Xác Định và Trích Xuất Sửa Đổi Bổ Sung (Amendment/Supplement Extraction)

**Mục đích**: Liên kết các sửa đổi bổ sung với các phần tử tương ứng

**Thuật toán**:

- Sử dụng regex pattern: `r'(?<!^)\[([0-9a-z]+)\]'` để tìm tất cả [n] trong chuỗi
- Loại trừ các [n] ở đầu dòng (những dòng bắt đầu bằng [n])

```python
def extract_and_append_amend_supplement(text, lst):
    pattern = r'(?<!^)\[([0-9a-z]+)\]'  # Negative lookbehind để loại bỏ đầu dòng
    matches = re.findall(pattern, text)
    for m in matches:
        lst.append(f"[{m}]")
    return lst
```

**Kết quả**: Từ điển ánh xạ từng cấp độ sang các sửa đổi của nó:

- `parts_amends_supplements`, `chapters_amends_supplements`
- `sections_amends_supplements`, `articles_amends_supplements`
- `clauses_amends_supplements`, `points_amends_supplements`

---

### 7. Xây Dựng Các Nút (Node Construction)

**Mục đích**: Tạo các đối tượng JSON đại diện cho mỗi phần tử

**Thuật toán: `build_node()` & `extract_symbol_content()`**

**a) `extract_symbol_content()` - Trích xuất thành phần của nút**

- Xác định loại nút (part, chapter, section, article, clause, point, amend_supplement)
- Trích xuất ký hiệu (symbol) - phần định danh (ví dụ: "Điều 1", "Chương II")
- Trích xuất nội dung - phần mô tả

```python
def extract_symbol_content(text: str):
    text = text.strip()
    for node_type, pattern in PATTERNS.items():
        m = re.match(pattern, text, re.IGNORECASE)
        if m:
            return node_type, m.group(1), m.group(2)  # type, symbol, content
    return None, None, text

# Ví dụ:
# "Điều 1. Định nghĩa" → ("article", "Điều 1", "Định nghĩa")
# "Chương II: Các quyền" → ("chapter", "Chương II", "Các quyền")
```

**b) `build_node()` - Xây dựng nút**

```python
def build_node(key: int, text: str):
    node_type, symbol, content = extract_symbol_content(text)

    if not node_type:
        return None

    return {
        "id": f"{node_type}_{key}",      # Định danh duy nhất
        "type": node_type,                # Loại nút
        "key": key,                       # Chỉ mục gốc
        "symbol": symbol,                 # Ký hiệu
        "content": content,               # Nội dung
    }
```

**c) `build_and_save_nodes()` - Lưu nút vào JSON**

- Nhóm các nút theo loại
- Lưu mỗi loại vào file JSON riêng trong thư mục `./items/`

**Kết quả**: 7 file JSON:

- `items/part.json`, `items/chapter.json`, `items/section.json`
- `items/article.json`, `items/clause.json`, `items/point.json`
- `items/amend_supplement.json`

---

### 8. Xây Dựng Mối Quan Hệ (Relationship Construction)

**Mục đích**: Tạo các mối liên kết giữa các nút

**Thuật toán: `build_relationships()`**

```python
def build_relationships(mapping, parents, childs, out_dir="./relationships"):
    """
    mapping: dict[parent_key] → list[child_key]
    parents: dict[key] → node (cha)
    childs: dict[key] → node (con)
    """
    relationships = []
    filename = ""

    for par_key, child_keys in mapping.items():
        if par_key not in parents:
            continue
        for ch_key in child_keys:
            if ch_key not in childs:
                continue

            # Tạo tên quan hệ: HAS_<LOẠI_CON>
            type_relation = f"HAS_{(childs[ch_key]['type']).upper()}"

            if not filename:
                filename = f"relationships_{parents[par_key]['type']}_{childs[ch_key]['type']}.json"

            relationships.append({
                "type": type_relation,
                'from': parents[par_key]["id"],     # ID cha
                'to': childs[ch_key]["id"],         # ID con
            })

    # Lưu vào file
    if filename:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, filename), "w", encoding='utf-8') as f:
            json.dump(relationships, f, ensure_ascii=False, indent=2)
```

**Các mối quan hệ được tạo**:

- `relationships_part_chapter.json` (Part → Chapter)
- `relationships_part_article.json` (Part → Article trực tiếp)
- `relationships_chapter_section.json` (Chapter → Section)
- `relationships_chapter_article.json` (Chapter → Article trực tiếp)
- `relationships_section_article.json` (Section → Article)
- `relationships_article_clause.json` (Article → Clause)
- `relationships_clause_point.json` (Clause → Point)
- `relationships_*_amend_supplement.json` (Tất cả → Amendment)

**Kết quả**: File JSON trong thư mục `./relationships/`

---

### 9. Kết Hợp Sửa Đổi Bổ Sung với Các Nút (Amendment-Node Linking)

**Mục đích**: Liên kết các sửa đổi bổ sung vào từng phần tử đã xây dựng

**Thuật toán: `match_amend_supplement()`**

```python
def match_amend_supplement(index_pars, pars_amends_supplements, mapping):
    """
    index_pars: danh sách chỉ mục của các cha
    pars_amends_supplements: dict[cha_text] → list[sửa đổi]
    mapping: dict[sửa đổi_text] → index_của_sửa_đổi
    """
    par_amend_supplement_indexes = defaultdict(list)

    # Tạo ánh xạ từ tiêu đề sang chỉ mục
    mapping_title_index = {
        title: idx
        for idx, title in zip(index_pars, pars_amends_supplements)
    }

    # Ánh xạ từng cha sang danh sách chỉ mục sửa đổi của nó
    for key, vals in pars_amends_supplements.items():
        par_amend_supplement_indexes[mapping_title_index[key]] = []
        for val in vals:
            par_amend_supplement_indexes[mapping_title_index[key]].append(mapping[val])

    return par_amend_supplement_indexes
```

**Kết quả**: 6 từ điển ánh xạ từng cấp độ sang chỉ mục sửa đổi của nó

---

## Các Thuật Toán Đặc Biệt (Special Algorithms)

### 1. **Binary Search cho Parent-Child Discovery**

- Sử dụng `bisect_left()` để tìm nhanh con đầu tiên của mỗi cha
- Độ phức tạp: O(m log n) thay vì O(mn)

### 2. **Smart Title Extraction**

- Tự động ghép các dòng tiếp theo (nếu không phải header) vào tiêu đề
- Giữ được toàn bộ ngữ cảnh mô tả

### 3. **Direct Dependency Filtering**

- Loại bỏ mối quan hệ dư thừa bằng cách kiểm tra xem một phần tử có nằm trong cấp độ con không
- Đảm bảo cây phân cấp sạch và không bị xáo trộn

### 4. **Negative Lookbehind Regex**

- `r'(?<!^)\[([0-9a-z]+)\]'` để tìm sửa đổi không ở đầu dòng
- Phân biệt giữa dòng sửa đổi (header) và sửa đổi nội tuyến

### 5. **Multi-level Hierarchical Mapping**

- Sử dụng `defaultdict` để quản lý mối quan hệ cha-con phức tạp
- Hỗ trợ các cấp độ phân cấp sâu (7 cấp)

---

## Cấu Trúc Đầu Ra (Output Structure)

```
./items/
├── part.json                 # [7-8 phần]
├── chapter.json             # [100+ chương]
├── section.json             # [300+ mục]
├── article.json             # [600+ điều]
├── clause.json              # [2000+ khoản]
├── point.json               # [5000+ điểm]
└── amend_supplement.json    # [100+ sửa đổi]

./relationships/
├── relationships_part_chapter.json
├── relationships_part_article.json
├── relationships_chapter_section.json
├── relationships_chapter_article.json
├── relationships_section_article.json
├── relationships_article_clause.json
├── relationships_clause_point.json
├── relationships_part_amend_supplement.json
├── relationships_chapter_amend_supplement.json
├── relationships_article_amend_supplement.json
├── relationships_clause_amend_supplement.json
└── relationships_point_amend_supplement.json
```

---

## Lợi Ích của Quy Trình

1. **Cấu Trúc Rõ Ràng**: Chuyển đổi tài liệu phẳng thành đồ thị có cấu trúc
2. **Hiệu Quả Tìm Kiếm**: Dễ dàng truy xuất bối cảnh liên quan trong RAG
3. **Khả Năng Mở Rộng**: Hỗ trợ thêm các loại nút/quan hệ mới
4. **Tính Nhất Quán**: Sửa đổi bổ sung được theo dõi ở tất cả cấp độ
5. **Tích Hợp Graph DB**: Dữ liệu đã sẵn sàng cho Neo4j hoặc các DBMS khác

---

## Yêu Cầu Kỹ Thuật

**Dependencies**:

- `BeautifulSoup4`: Phân tích HTML
- `regex`: Nhận diện cấu trúc
- `json`: Lưu trữ nút và quan hệ
- `collections.defaultdict`: Quản lý dữ liệu phức tạp
- `bisect`: Binary search cho hiệu suất

**Đầu Vào**: `quochoi_full.html`
**Đầu Ra**: Thư mục `items/` và `relationships/` chứa toàn bộ dữ liệu đồ thị
