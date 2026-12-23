# RAG research and model selection

**Date:** 3 November 2026  
**Project:** Legal Aid Provider (local Indian legal information portal)

## Decision

Keep the current dense-plus-lexical retrieval as the first stage: FAISS semantic search, SQLite FTS5 exact-term search, and Reciprocal Rank Fusion (RRF). Retrieve a bounded shortlist of up to 30 passages, then apply an optional local cross-encoder reranker before selecting up to five passages for the answer. Keep source metadata with every passage, instruct Ollama to answer only from that evidence, and abstain when evidence is weak.

This is the best-fit *architecture* for this project today: it retains the already-built 211,691-record indexes, keeps exact Act/section matching alongside paraphrase retrieval, and places the slower model only on a small candidate set. RRF has no learned parameters and therefore needs no project-specific training labels. The shortlist and reranker limits bound extra compute. The model that ranks best for Indian legal questions is **not yet empirically established** because the project has no judged legal-query set.

## Approaches compared

| Approach | Strength | Cost or limitation | Fit here |
|---|---|---|---|
| Dense-only bi-encoder (current FAISS model) | Fast semantic matching for paraphrases | Exact section numbers and named provisions can be missed | Keep as one retrieval channel |
| Lexical FTS5 (current) | Good for exact names, numbers, and phrases | Misses synonyms and paraphrases | Keep as one retrieval channel |
| Hybrid RRF (current retrieval) | Merges independent rankings without requiring score calibration or training data | Does not deeply compare a question with each passage; candidate cutoffs still matter | Best low-cost first stage for the existing system |
| Cross-encoder reranker | Reads each query-passage pair jointly and can improve ordering of a shortlist | More compute per query; model-domain fit must be measured | Add as optional second stage, never over the whole corpus |
| ColBERT/late interaction | Fine-grained token matching with scalable retrieval designs | Requires a separate representation/index and migration work | Not justified before evaluating the existing hybrid index |
| LLM query rewriting or agentic retrieval | Can recover alternate phrasings and multi-step searches | Adds latency and can alter legally important facts or section numbers | Defer until evaluation shows a recall problem |

## Model candidate

The first reranker candidate is `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`. Its model card describes an mMiniLM cross-encoder trained on mMARCO, a machine-translated MS MARCO dataset covering 14 languages including Hindi. It is smaller than the 2.27 GB BGE reranker v2 M3 weight file, but it is still a roughly 471 MB model file and is trained for general web passage retrieval, not Indian law. Its support for Hindi does not establish support for every language offered by this portal or legal accuracy.

The BGE reranker v2 M3 model is a multilingual alternative, but its repository lists a 2.27 GB weights file. This adds a larger local storage and memory cost, so it is not the first candidate for this machine without measured need.

For answer generation, the installed `llama3.2:latest` is a 3B-class local model. Meta's card officially lists Hindi among eight supported languages; the current portal also offers Tamil, Telugu, Bengali, Marathi, Gujarati, and Kannada. Qwen3.5 has 2B and 4B local variants in Ollama's library, and Qwen's model card claims broad multilingual coverage. The 2B variant is the first comparison candidate because its listed disk size is in the same range as the installed model. These model-family claims are not legal-answer quality evidence; the included comparison runner uses identical retrieved passages and synthetic English/Tamil questions, and human review of grounding remains necessary.

**Local pilot outcome (3 November 2026):** using the same retrieved Consumer Protection Act passages, Llama 3.2 completed the English synthetic query in roughly 25–29 seconds. Qwen3.5 2B took roughly 47 seconds and misattributed a product-seller liability rule to Section 84; the retrieved Section 84 source is titled and worded as product-manufacturer liability, while Section 86 is titled product-seller liability. Qwen did not complete the Tamil run within the 120-second request timeout. This is one synthetic example per output language and is not a statistically meaningful benchmark, but it provides no basis to switch. Keep Llama active and gather a judged, multi-query multilingual sample before further model changes. A targeted application consistency check now detects this seller/manufacturer role reversal when the section title is present. It does not verify general claim entailment.

For dense retrieval, BGE-M3 is a stronger *candidate to evaluate* than the current English MiniLM embedder for cross-lingual Indian-language queries. It supports dense, sparse, and multi-vector retrieval across 100+ languages, but changing to it changes embedding dimensions and requires building a full shadow index. FAISS itself remains an appropriate nearest-neighbour index and is not an embedding model to replace.

## Implemented in this step

- Kept RRF as the active first-stage ranker.
- Increased the bounded shortlist passed to source selection from 15 to at most 30.
- Added `backend/rag/reranker.py`, which can load a cross-encoder **only from local cache/files** when `RAG_RERANKER_MODEL` is configured. It never downloads weights at runtime and falls back to RRF if loading or inference fails.
- Left `RAG_RERANKER_MODEL` unset in the active project configuration because no reranker weights have been installed or evaluated. Ollama remains the answer generator; it is not used as a ranker because using a generative model for each passage would add latency and less predictable ranking.
- Made RAG status expose whether the optional reranker is configured and loaded.
- Added `backend/rag/compare_local_generators.py` to compare the installed model and Qwen3.5 2B on identical retrieved English legal passages and English/Tamil outputs without writing test chats to MySQL.
- The comparison runner now reports model timeouts and HTTP failures without aborting the remaining comparisons.

## Evidence and evaluation needed before enabling a model

Create a manually reviewed, privacy-safe set of questions spanning exact section/Act lookups, everyday paraphrases, Hindi and other supported languages, overlapping statutes, follow-ups, and questions absent from the corpus. Label relevant chunk IDs. Compare current RRF against the reranked shortlist using Recall@k, MRR/nDCG, citation support, abstention quality, and CPU latency. Tune only on a development set and keep a held-out set for the final comparison. A model score is a ranking signal, not a probability that a legal claim is correct.

**Current baseline smoke run (3 November 2026):** the 12-query synthetic development fixture returned Hit@5 1.00, mean Recall@5 1.00, MRR@5 1.00 across 9 answerable questions, and abstained correctly on all 3 unanswerable questions. The fixture and machine-readable result are `backend/rag/evaluations/retrieval_smoke_v0_1.json` and `backend/rag/evaluations/results/retrieval_smoke_v0_1.json`. It checks plumbing and known examples only. Its small, single-label, unreviewed sample cannot compare FAISS, embeddings, RRF, or rerankers; no model/index replacement is justified by this score.

Do not replace the live embedding model/index solely from a public multilingual benchmark. First generate a separate versioned BGE-M3 index and compare it against the current index on the same judged English, Hindi, Tamil, Telugu, Bengali, Marathi, Gujarati, and Kannada questions. Track retrieval relevance, source-level citation support, index build time/size, query latency, and RAM. Keep FAISS unless another index wins that same practical comparison.

## Sources

- Cormack, Clarke, and Büttcher, [Reciprocal Rank Fusion outperforms Condorcet and individual rank learning methods (SIGIR 2009)](https://doi.org/10.1145/1571941.1572114).
- Thakur et al., [BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models](https://arxiv.org/abs/2104.08663).
- Sentence Transformers, [Retrieve & Re-Rank documentation](https://www.sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html), describing a fast retriever followed by cross-encoder scoring of a bounded candidate set.
- Hugging Face model card, [multilingual mMARCO MiniLM cross-encoder](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1).
- BAAI, [BGE reranker v2 M3 model card](https://huggingface.co/BAAI/bge-reranker-v2-m3).
- Meta, [Llama 3.2 model card](https://github.com/meta-llama/llama-models/blob/main/models/llama3_2/MODEL_CARD.md).
- Ollama, [Qwen3.5 model library](https://ollama.com/library/qwen3.5) and [Llama 3.2 model library](https://ollama.com/library/llama3.2).
- Qwen Team, [Qwen3.5 model card](https://huggingface.co/Qwen/Qwen3.5-2B).
- Stanford, [ColBERTv2 paper](https://arxiv.org/abs/2112.01488).
