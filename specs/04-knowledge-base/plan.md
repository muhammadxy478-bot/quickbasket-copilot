# Plan: Help center knowledge base

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Load only the Markdown help-center articles and preserve each article's title and section context. Split long sections into bounded, overlapping chunks, then embed and index those chunks in the configured Qdrant collection. Rebuild the collection from scratch and expose a search that returns up to three ranked, above-cutoff results or a clear error. Add the rebuild-index command using the configured embeddings and Qdrant client.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | New | Implements `load_help_pages`, `split_pages`, `build_index`, and `HelpSearch` / `HelpSearch.search` exactly as specified. |
| `copilot/cli.py` | Changed | Adds the `rebuild-index` command and prints page and chunk totals. |
| `tests/test_knowledge.py` | New | Provides one offline test for each acceptance criterion, using `fake_embeddings()` and `memory_qdrant()` where appropriate; mocks client selection instead of contacting Qdrant Cloud. |

## 3. Data
The index contains one record per text chunk. Each chunk retains its text and source metadata:

```text
text: "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, for damaged, wrong item, missing or expired."
metadata:
  file: "08-refund-time-limits.md"
  title: "Refund time limits"
  heading: "Fresh items"
  source: "Refund time limits › Fresh items"
```

The search response is `{"found": bool, "results": [{"text": str, "source": str, "file": str, "score": float}], "error": str | None}`. The index is replaceable derived data; a rebuild removes the existing configured collection before inserting the current chunks.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | Folder containing Markdown help articles. | One LangChain `Document` per `.md` file; metadata `file` and `title`. | K1 |
| `split_pages(pages, max_chars=800)` | Help-page `Document`s. | Chunk `Document`s with `file`, `title`, `heading`, and `source` metadata. | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | Qdrant client, embedding model, collection name, help folder. | `{"pages": int, "chunks": int}` after replacing the collection contents. | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | Qdrant client, same embedding model used for indexing, collection name, minimum score. | Search object. | K3, K4, K6, K7, K8 |
| `HelpSearch.search(query)` | Search text. | `{"found": bool, "results": [{"text": str, "source": str, "file": str, "score": float}], "error": str | None}`. | K3, K6, K7, K8 |
| `copilot.cli` command `rebuild-index` | Command-line invocation; settings supply the collection, embeddings, and client. | Prints page and chunk counts. | K4, K5 |

## 5. Screens
No customer-facing screen is part of this feature. Staff invoke the rebuild command in a terminal and see the resulting page and chunk counts.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1_a_load_help_pages_uses_help_center_articles` | K1-a | `tests/test_knowledge.py` |
| `test_K2_a_split_pages_preserves_section_metadata` | K2-a | `tests/test_knowledge.py` |
| `test_K2_b_split_pages_limits_length_with_overlap` | K2-b | `tests/test_knowledge.py` |
| `test_K3_a_index_and_search_use_configured_embeddings` | K3-a | `tests/test_knowledge.py` |
| `test_K4_a_build_index_uses_cloud_client_when_configured` | K4-a | `tests/test_knowledge.py` |
| `test_K4_b_build_index_uses_local_client_without_cloud_url` | K4-b | `tests/test_knowledge.py` |
| `test_K5_a_rebuild_reports_counts_without_duplicates` | K5-a | `tests/test_knowledge.py` |
| `test_K6_a_search_returns_three_best_results_with_sources` | K6-a | `tests/test_knowledge.py` |
| `test_K7_a_search_returns_not_found_below_cutoff` | K7-a | `tests/test_knowledge.py` |
| `test_K8_a_search_returns_error_when_qdrant_is_unavailable` | K8-a | `tests/test_knowledge.py` |

All tests run without Gemini or Qdrant Cloud access. The cloud/local selection checks use a mocked client constructor; in-memory Qdrant and fake embeddings cover indexing and search behavior.

## 7. Risks
- Embedding dimensions and the Qdrant collection vector size must agree; verify dimensions before storing chunks.
- Similarity scores depend on the configured model. K7 uses a controlled below-cutoff score, while search quality tuning against the evaluation set is outside this feature's tests.
- Qdrant may fail during collection rebuild as well as search; failures must remain visible rather than being reported as a successful index or search.
