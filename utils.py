import re
from collections import defaultdict
from bisect import bisect_left
import json
import re
import os

LEVEL_KEYWORDS = [
    r"^\s*Phần\b",
    r"^\s*Chương\b",
    r"^\s*Mục\b",
    r"^\s*Điều\b",
    r"^\s*\d+[a-z]?\.",
    r"^\s*[a-z]\)"
]

patterns = {
    "parts": r"^\s*Phần\s+thứ\s+[a-zA-ZÀ-Ỹà-ỹ]+",
    "chapters": r"^\s*Chương\s+[IVXLCDM]+",
    "sections": r"^\s*Mục\s+\d+",
    "articles": r"^\s*Điều\s+\d+[a-z]?",
    "clauses": r"^\s*\d+[a-z]?\.",
    "points": r"^\s*[a-z]\)",
    "amend_supplement": r"^\s*\[\d+\]"
}


PATTERNS = {
    "part":  r'^\s*(Phần\s+thứ\s+[a-zA-ZÀ-Ỹà-ỹ]+)\s*:\s*(.+)',
    "chapter": r'^\s*(Chương\s+[IVXLCDM]+)\s*:\s*(.+)',
    "section":   r'^\s*(Mục\s+[0-9]+)\s*:\s*(.+)',
    "article":  r'^\s*(Điều\s+[0-9a-zA-Z]+)\.\s*(.+)',
    "clause": r'^\s*((?:Khoản\s+)?[0-9]+[a-z]?)\.\s*(.+)',
    "point":  r'^\s*([a-z]+)\)\s*(.+)',
    'amend_supplement': r'^s*(\[[0-9]+\])\s*(.+)'
}
def extract_and_append_amend_supplement(text, lst):
    pattern = r'(?<!^)\[([0-9a-z]+)\]'
    matches = re.findall(pattern, text)

    for m in matches:
        lst.append(f"[{m}]")
    
    return lst


def extract_index_pattern(texts, pattern):
    index_parts = []
    for idx, line in enumerate(texts):
        if re.match(pattern, line.strip()):
            index_parts.append(idx)
    return index_parts

def is_level_header(text):
    text = text.strip()
    return any(re.match(k, text) for k in LEVEL_KEYWORDS)


def is_title_line(text):
    if not text.strip():
        return False
    return not is_level_header(text)


def get_smart_title(texts, start_idx, boundary):
    out = [texts[start_idx]]
    i = start_idx + 1
    while i < boundary and i < len(texts):
        line = texts[i]
        if not is_title_line(line):
            break
        out.append(line)
        i += 1
    final_title = (out[0] + ": " + " — ".join(out[1:])) if len(out) > 1 else out[0]
    return final_title


def find_first_child(parent_indexes, child_indexes):
    result = [None] * len(parent_indexes)
    for i, p_idx in enumerate(parent_indexes):
        ci = bisect_left(child_indexes, p_idx + 1)
        if ci >= len(child_indexes):
            continue
        if i < len(parent_indexes) - 1:
            if child_indexes[ci] >= parent_indexes[i + 1]:
                continue
        result[i] = (child_indexes[ci], ci)
    return result


def group_children(parent_indexes, child_indexes, texts, boundary):
    out = defaultdict(list)
    for i, p_idx in enumerate(parent_indexes):
        key = get_smart_title(texts, p_idx, boundary)
        if key in out.keys():
            key = key + f"({p_idx})"
        out[key] = []
        next_parent = parent_indexes[i+1] if i < len(parent_indexes)-1 else float('inf')
        for c_idx in child_indexes:
            if p_idx < c_idx < next_parent:
                out[key].append({
                    "index": c_idx,
                    "text": get_smart_title(texts, c_idx, boundary)
                })

    return out


def group_children_indexes(parent_indexes, child_indexes, texts, boundary):
    out = defaultdict(list)
    for i, p_idx in enumerate(parent_indexes):
        out[p_idx] = []
        next_parent = parent_indexes[i + 1] if i < len(parent_indexes) - 1 else boundary
        for c_idx in child_indexes:
            if p_idx < c_idx < next_parent:
                out[p_idx].append(c_idx)
    return out

def valid_index(index_items, boundary=float('inf')):
    index_items_valid = [idx for idx in index_items if idx < boundary]
    return index_items_valid

def show_parent_child(parents_childs):
    for parent, childs in parents_childs.items():
        print(f"{parent}")
        for child in childs:
            print(f"\t{child['text']}")


def get_max_len(parents_childs):
    max_len = 0
    max_text = ""    
    for parent, childs in parents_childs.items():
        for child in childs:
            text = child["text"].strip()
            word_count = len(text.split())
            if max_len < word_count:
                max_len = word_count
                max_text = text
    return max_len, max_text

def extract_max_amend_supplement(items):
    max_len = 0
    max_item = None
    for key, value in items.items():
        if len(value) > max_len:
            max_len = len(value)
            max_item = key
    return max_len, max_item

def extract_amend_supplement(keys):
    keys_amends_supplements = defaultdict(list) 
    for key in keys:
        lst = []
        keys_amends_supplements[key] = extract_and_append_amend_supplement(key, lst)
    return keys_amends_supplements



def extract_symbol_content(text: str):
    text = text.strip()
    for node_type, pattern in PATTERNS.items():
        m = re.match(pattern, text, re.IGNORECASE)
        if m:
            return node_type, m.group(1), m.group(2)
    return None, None, text

def build_node(key: int, text: str):
    node_type, symbol, content = extract_symbol_content(text)

    if not node_type:
        return None
    
    return {
        "id": f"{node_type}_{key}",
        "type": node_type,
        "key": key,
        "symbol": symbol,
        "content": content,
    }

def build_and_save_nodes(
        indices,
        texts,
        build_node_fn,
        out_dir='.'
): 
    os.makedirs(out_dir, exist_ok=True)
    grouped = defaultdict(list)
    for key, text in zip(indices, texts):
        node = build_node_fn(key, text)

        if not node or "type" not in node:
            continue

        grouped[node["type"]].append(node)
    for node_type, nodes in grouped.items():
        path = f"{out_dir}/{node_type}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(nodes, f, ensure_ascii=False, indent=2)

        print(f"Saved {len(nodes)} nodes → {path}")


def load_nodes_by_key(path):
    with open(path, encoding='utf-8') as f:
        nodes= json.load(f)
    return {
        node['key']: node for node in nodes
    }


def build_relationships(mapping, parents, childs, out_dir = "./relationships"):
    relationships = []
    filename = ""
    for par_key, child_keys in mapping.items():
        if par_key not in parents:
            continue
        for ch_key in child_keys:
            if ch_key not in childs:
                continue
            type_relation = f"HAS_{(childs[ch_key]['type']).upper()}"
            if not filename:
                filename = f"relationships_{parents[par_key]['type']}_{childs[ch_key]['type']}.json"
            relationships.append({
                "type": type_relation,
                'from': parents[par_key]["id"],
                'to': childs[ch_key]["id"],
            })
    if filename:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir,filename), "w", encoding='utf-8') as f:
            json.dump(relationships, f, ensure_ascii=False, indent=2)
        print(f"Created {len(relationships)} relationships")


def filter_direct_article_dependencies(
        parts_articles_indexes,
        chapters_articles_indexes,
        sections_articles_indexes,
):
    articles_in_sections = set()
    for lst in sections_articles_indexes.values():
        articles_in_sections.update(lst)

    articles_in_chapters = set()
    for lst in chapters_articles_indexes.values():
        articles_in_chapters.update(lst)

    direct_chapter_articles = {}
    for ch_key, article_keys in chapters_articles_indexes.items():
        direct = [
            a for a in article_keys
            if a not in articles_in_sections
        ]
        if direct:
            direct_chapter_articles[ch_key] = direct


    direct_part_articles = {}
    for part_key, article_keys in parts_articles_indexes.items():
        direct = [
            a for a in article_keys
            if a not in articles_in_chapters
            and a not in articles_in_sections
        ]
        if direct:
            direct_part_articles[part_key] = direct

    return direct_part_articles, direct_chapter_articles


def valid_par_child_indexes(parents_indexes, childs_indexes):
    childs_indexes_valid =  defaultdict(list)
    for ch_key, ch_vals in childs_indexes.items():
        childs_indexes_valid[ch_key] = ch_vals.copy()
        for pa_key, pa_vals in parents_indexes.items():
            if ch_key > pa_key:
                continue
            childs_indexes_valid[ch_key] = list(sorted((set(childs_indexes_valid[ch_key]) | set(pa_vals)) ^ set(pa_vals)))
    return childs_indexes_valid

def valid_par_child_nodes(parents_indexes, childs_nodes):
    childs_indexes_valid =  defaultdict(list)
    for child_key, child_vals in childs_nodes.items():
        childs_indexes_valid[child_key] = child_vals.copy()
        for par_idx in parents_indexes:
            min_ = min([val['index'] for val in childs_indexes_valid[child_key]])
            max_ = max([val['index'] for val in childs_indexes_valid[child_key]])
            if min_ < par_idx < max_:
                childs_indexes_valid[child_key] = [
                    val for val in child_vals
                    if val['index'] < par_idx
                ]
    return childs_indexes_valid
