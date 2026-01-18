# RAG (Retrieval-Augmented Generation) Architecture

## 1. Overview

RAG system sử dụng kỹ thuật tìm kiếm vector (Vector Search) kết hợp với re-ranking để trích xuất các đoạn văn bản liên quan từ cơ sở pháp luật, sau đó sử dụng chúng làm context cho LLM để trả lời câu hỏi.

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         User Question                            │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
        ┌────────────────────────────────────┐
        │    1. Embedding & Vector Search    │
        │  (SentenceTransformer + FAISS)     │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  2. Retrieve Top-K Documents       │
        │     (FAISS Similarity Search)      │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  3. Group by Article (Điều)        │
        │  (Resolve article structure)       │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  4. Pre-ranking (FAISS Distance)   │
        │  (Sort by minimum distance)        │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  5. Re-ranking (CrossEncoder)      │
        │  (Semantic relevance scoring)      │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  6. Build Filtered Context Trees   │
        │  (Article → Clause → Point)        │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │  7. Format Final Context           │
        │  (With amendments/supplements)     │
        └────────────┬───────────────────────┘
                     │
                     ▼
        ┌────────────────────────────────────┐
        │     Final Context + Document IDs   │
        │     (Ready for LLM Input)          │
        └────────────────────────────────────┘
```

---

## 3. Component Details

### 3.1 Data Storage Layer (Neo4j)

**Database Structure:**

- **Node Types:**
  - `Article` (Điều): Các bài viết chính
  - `Clause` (Khoản): Các khoản trong bài viết
  - `Point` (Điểm): Các điểm trong khoản
  - `Amend_Supplement` (Sửa đổi/Bổ sung): Các sửa đổi

- **Relationships:**
  - `Article -[:HAS_CLAUSE]-> Clause`
  - `Clause -[:HAS_POINT]-> Point`
  - `* -[:HAS_AMEND_SUPPLEMENT]-> Amend_Supplement`

- **Node Attributes:**
  - `id`: Unique identifier (e.g., "Article_1")
  - `symbol`: Display symbol (e.g., "Điều 1")
  - `content`: Text content
  - `type`: Node type for filtering

---

### 3.2 Embedding Layer

**Model:** `keepitreal/vietnamese-sbert`

- Specialized for Vietnamese semantic embeddings
- Provides contextual understanding of legal terminology

**Vector Store:** FAISS (Facebook AI Similarity Search)

- **Location:** `vector_store/faiss_index_v2`
- **Persistence:** Saved to disk for fast loading
- **Distance Metric:** L2 distance (similarity_search_with_score)

**Processing Pipeline:**

```python
1. Load all nodes from Neo4j as Document objects
2. Generate embeddings using SentenceTransformer
3. Create FAISS index from embeddings
4. Save index locally for future use
```

---

### 3.3 Retrieval Stage

**Vector Search (FAISS)**

- Query the embedding model with user question
- Retrieve top-k × 2 documents based on L2 distance
- Distance score: Smaller = Better similarity

**Output:**

- List of retrieved documents with metadata (id, symbol, type)
- Score mapping for each document

---

### 3.4 Grouping & Article Resolution

**Function:** `group_retrieved_by_article()`

Groups retrieved documents by their parent Article with tracking:

- `raw_nodes`: Documents directly hit
- `clauses`: Clause IDs containing hits
- `points`: Point IDs directly hit

**Function:** `resolve_article_anchor()`

Maps documents to their article hierarchy:

- Article → Article
- Clause → (Article, Clause, None)
- Point → (Article, Clause, Point)

Invalid types (Part, Chapter, Section) are filtered out.

---

### 3.5 Pre-ranking Stage

**Method:** Minimum FAISS Distance

For each article group, calculate:

```
article_score = min(distance of all related documents)
```

**Result:** Articles sorted by pre-rank, maintaining original distance ordering.

---

### 3.6 Re-ranking Stage (CrossEncoder)

**Model Options:**

1. Vietnamese: `VoVanPhuc/sup-SimCSE-VietNamese-phobert-base`
2. Multilingual: `cross-encoder/ms-marco-MiniLM-L-6-v2`

**Process:**

1. Build formatted tree text for each article candidate
2. Create (question, article_text) pairs
3. Batch predict semantic relevance scores
4. Re-rank articles by score (higher = better)

**Input Truncation:**

- Question: 200 characters
- Article text: 1500 characters

---

### 3.7 Context Building

**Function:** `build_filtered_article_tree()`

Builds hierarchical context based on retrieval results:

**Rule for Article Hit (hit directly):**

- No clause/point hits → Include all clauses and points
- Has clause/point hits → Include only hit clauses/points

**Rule for Non-direct Hit (only clause/point hit):**

- Clause hit → Include all points in that clause
- Point hit → Include only that point

**Output Structure:**

```json
{
  "article": "Article_1",
  "amend": [{"id": "...", "content": "..."}],
  "clauses": [
    {
      "id": "Clause_1",
      "amend": [...],
      "points": [
        {
          "id": "Point_1",
          "amend": [...]
        }
      ]
    }
  ]
}
```

---

### 3.8 Context Formatting

**Format Output:**

```
Điều 1. [Content]
  (Sửa đổi, bổ sung: [Amendment content])
  Khoản 1. [Clause content]
    (Sửa đổi, bổ sung: [Amendment])
    Điểm a. [Point content]
      (Sửa đổi, bổ sung: [Amendment])
```

**Metadata Added:**

- `_pre_score`: Original FAISS distance
- `_post_score`: CrossEncoder relevance score
- `_rank_before`: Rank from pre-stage
- `_rank_after`: Rank from re-stage

---

## 4. Key Functions

### 4.1 Main Pipeline

**Function:** `create_context_rr()`

```python
def create_context_rr(
    question,
    top_k=5,                    # FAISS search multiplier
    rerank_top_n=3,            # Final context articles count
    use_rerank=True            # Enable CrossEncoder re-ranking
)
```

**Returns:**

```python
{
    "context": "formatted_context_string",
    "trees": [article_tree_objects],
    "article_scores": [ranking_info]
}
```

### 4.2 Batch Processing

**Function:** `create_contextV2()`

Processes multiple questions from JSONL file:

- Skips already processed questions
- Handles errors gracefully
- Saves results incrementally
- Optional sleep between requests

---

## 5. Performance Characteristics

### Time Complexity

- Vector search: O(k × d) where k=top_k, d=embedding_dim
- Grouping: O(n) where n=retrieved_documents
- Pre-ranking: O(articles)
- CrossEncoder: O(articles × text_length)

### Space Complexity

- FAISS index: ~1GB for ~10K documents
- Vector cache: O(batch_size × embedding_dim)
- Node metadata cache: ~100MB

### Optimization Tips

1. Adjust `top_k` based on corpus size (larger corpus → larger k)
2. Use `rerank_top_n` to control final context size
3. Batch CrossEncoder predictions for efficiency
4. Cache node metadata in memory

---

## 6. Integration with LLM

The formatted context is then used as input to LLM:

```python
prompt = f"""Context:
{context}

Question: {question}

Answer:"""

response = llm.generate(prompt)
```

---

## 7. Error Handling

**Edge Cases Handled:**

1. Empty retrieval results → Return empty context
2. No valid article grouping → Return empty context
3. CrossEncoder batch processing errors → Fallback to pre-ranking
4. Invalid node references → Skip and continue

---

## 8. Configuration Parameters

| Parameter           | Default                     | Notes                                              |
| ------------------- | --------------------------- | -------------------------------------------------- |
| `top_k`             | 5                           | Multiplier for FAISS search (actual k = top_k × 2) |
| `rerank_top_n`      | 3                           | Number of articles in final context                |
| `embedding_model`   | vietnamese-sbert            | SentenceTransformer model                          |
| `reranker_model`    | ms-marco-MiniLM-L-6-v2      | CrossEncoder model                                 |
| `vector_store_path` | vector_store/faiss_index_v2 | FAISS index location                               |
| `batch_size`        | 4                           | CrossEncoder batch size                            |
| `question_truncate` | 200                         | Max question chars for re-ranking                  |
| `text_truncate`     | 1500                        | Max text chars for re-ranking                      |

---

## 9. Data Flow Example

**Input:**

```
Question: "Quyền tài sản đối với tác phẩm bao gồm những gì?"
```

**Step-by-step:**

1. Embed question using Vietnamese SBERT
2. FAISS finds 10 similar documents (top_k × 2)
3. Group by articles → 5 unique articles
4. Pre-rank: Sort by min distance
5. CrossEncoder re-rank: Evaluate relevance
6. Select top-3 articles after re-ranking
7. Build filtered trees for those 3 articles
8. Format context with amendments
9. Return context + document IDs

**Output:**

```json
{
  "context": "Điều 1. [Article content]...",
  "document_ids": ["Article_1", "Clause_1", "Point_1"],
  "article_scores": [
    {"article": "...", "_pre_score": 0.12, "_post_score": 0.85, ...}
  ]
}
```

---

## 10. Notes & Improvements

### Current Limitations

1. No semantic caching of embeddings
2. No query expansion or synonym handling
3. Fixed tree structure (no heterogeneous graph patterns)
4. Single-pass re-ranking (no iterative refinement)

### Potential Enhancements

1. **Query Expansion:** Use synonyms or semantic variants
2. **Hybrid Search:** Combine vector search with BM25
3. **Multi-hop Reasoning:** Use graph traversal for related articles
4. **Iterative Refinement:** Re-rank based on LLM feedback
5. **Caching:** Cache embeddings and rankings for repeated queries
6. **Adaptive Parameters:** Auto-tune top_k based on query type
