# Multilingual Retrieval Evaluation Report

## 1. Objective

Evaluate lexical, semantic and hybrid retrieval using BGE-M3 and BM25 on MLQA, with particular attention to cross-lingual retrieval and score fusion.

## 2. Experimental setup

- 150 queries per scenario; four scenarios (600 query-scenario evaluations).
- Query → document languages: Arabic → Arabic, Arabic → English, English → Arabic, English → English.
- Corpus sizes: 439, 439, 438 and 600 documents respectively.
- Metrics: Hit@1, Hit@3 and MRR@10. Reported aggregate values are macro-averages across scenarios.
- Raw Hybrid uses 0.5 × dense score + 0.5 × sparse score, without min-max normalization.
- Weight sweep: dense weight from 0.0 to 1.0 in steps of 0.1; sparse weight = 1 − dense weight.

Hit@k measures whether at least one relevant document appears in the top k. MRR@10 averages the reciprocal rank of the first relevant document within the top 10 (zero if absent).

## 3. Methods and differences

| Method | Signal / fusion | Main distinction |
|---|---|---|
| BM25 | Lexical term matching | Corpus-based term statistics; limited direct cross-language matching. |
| BGE-M3 Dense | Single-vector semantic similarity | Captures meaning across languages. |
| BGE-M3 Sparse | Learned token weights | Lexical matching with learned weights; limited when token overlap is low. |
| Raw Hybrid | Weighted sum of raw dense and sparse scores | Preserves original score magnitudes. |
| WSF MinMax | Weighted sum after per-query min-max scaling | Rescales each signal to a common range; may amplify weak signals. |
| RRF Original | Reciprocal rank fusion | Combines ranks rather than score magnitudes. |
| RRF Filtered | RRF with zero sparse scores excluded | Reduces contributions from zero-score sparse matches. |

Raw Hybrid: `S = alpha * dense + (1 - alpha) * sparse`.

Min-max: `S_norm = (S - S_min) / (S_max - S_min)` (requires handling constant scores).

RRF: `S = sum(1 / (k + rank_i))`, where k is the rank constant and ranks start at 1. RRF ignores score magnitude; candidate selection, ties and missing ranks matter.

## 4. Overall results

| Method | Hit@1 (%) | Hit@3 (%) | MRR@10 |
|---|---:|---:|---:|
| Raw Hybrid | 73.00 | 84.17 | 0.7984 |
| BGE-M3 Dense | 70.00 | 81.83 | 0.7732 |
| RRF Filtered | 54.83 | 74.33 | 0.6629 |
| WSF MinMax | 51.17 | 75.17 | 0.6472 |
| RRF Original | 42.67 | 50.67 | 0.5157 |
| BGE-M3 Sparse | 35.83 | 43.17 | 0.4017 |
| BM25 | 34.84 | 42.17 | 0.3908 |

Raw Hybrid leads on average and has the highest MRR@10 in every scenario. Compared with Dense, it improves mean MRR@10 by 0.0252 (about 3.3% relative) and Hit@1 by 3 percentage points.

## 5. MRR@10 by scenario

| Method | ara-ara | ara-eng | eng-ara | eng-eng |
|---|---:|---:|---:|---:|
| BM25 | 0.5939 | 0.0668 | 0.0736 | 0.8288 |
| BGE-M3 Sparse | 0.5835 | 0.1097 | 0.0663 | 0.8474 |
| BGE-M3 Dense | 0.7027 | 0.7702 | 0.7454 | 0.8747 |
| Raw Hybrid | **0.7474** | **0.7746** | **0.7584** | **0.9132** |
| WSF MinMax | 0.6960 | 0.4124 | 0.5762 | 0.9042 |
| RRF Original | 0.6719 | 0.2796 | 0.2304 | 0.8809 |
| RRF Filtered | 0.6719 | 0.4918 | 0.6069 | 0.8809 |

### Raw Hybrid vs Dense

| Scenario | Dense | Raw Hybrid | Absolute MRR gain |
|---|---:|---:|---:|
| ara-ara | 0.7027 | 0.7474 | +0.0447 |
| ara-eng | 0.7702 | 0.7746 | +0.0044 |
| eng-ara | 0.7454 | 0.7584 | +0.0130 |
| eng-eng | 0.8747 | 0.9132 | +0.0385 |

The largest gains occur in same-language retrieval. Dense is the dominant signal across languages, while lexical matching adds useful information within a language.

## 6. Sparse score diagnostics

| Scenario | Zero sparse scores (%) | Queries with all-zero sparse scores |
|---|---:|---:|
| ara-ara | 35.08 | 0 |
| ara-eng | 97.28 | 12 |
| eng-ara | 94.83 | 80 |
| eng-eng | 26.31 | 0 |

Sparse scores are predominantly zero in cross-lingual retrieval, consistent with limited shared token overlap. Dense embeddings remain much stronger in these scenarios.

## 7. Why fusion methods differ

### Raw Hybrid vs WSF MinMax

Both are weighted score fusion. The difference is normalization, not the existence of weights. Min-max scaling can turn a tiny sparse score difference into a large normalized difference. This may give weak lexical signals disproportionate influence, especially across languages. Inspect per-query score distributions to verify this explanation.

### Raw Hybrid vs RRF

Raw Hybrid retains score magnitudes. RRF uses ranks, so even weak or tied scores can affect ranking if the implementation assigns ranks to them. Filtering zero sparse scores improved cross-lingual MRR from 0.2796 to 0.4918 (ara-eng) and 0.2304 to 0.6069 (eng-ara), but remained below Dense. This supports the importance of handling zero scores, without proving it is the only cause.

## 8. Weight tuning

| Scenario | Best dense weight | Sparse weight | MRR@10 |
|---|---:|---:|---:|
| ara-ara | 0.5 | 0.5 | 0.7474 |
| ara-eng | 0.6 | 0.4 | 0.7774 |
| eng-ara | 0.3 / 0.4 / 0.5 | 0.7 / 0.6 / 0.5 | 0.7584 |
| eng-eng | 0.4 | 0.6 | 0.9138 |

Ties are based on reported precision. The 0.5/0.5 baseline is competitive across all scenarios. Small gains from tuning should be validated on held-out queries before adopting language-specific weights.

## 9. BM25 and BGE-M3 Sparse

BM25 uses lexical term statistics; BGE-M3 Sparse uses learned token weights. Neither is a substitute for dense semantic matching across languages. Sparse outperforms BM25 in English-English and Arabic-English, but BM25 is slightly better in Arabic-Arabic and English-Arabic. Neither standalone result establishes whether adding BM25 to the hybrid would help. Test that as a separate ablation before adding complexity.

## 10. Recommended baseline and next experiments

Use BGE-M3 Dense + Sparse raw score fusion at 0.5/0.5 as the initial baseline. Encode and store document representations at ingestion; encode each query at search time. Benchmark on the actual application corpus before deployment.

Next compare:

1. Dense only.
2. Raw Hybrid (Dense + Sparse).
3. Raw Hybrid followed by BGE-M3 multi-vector late-interaction reranking.
4. Raw Hybrid followed by a cross-encoder reranker.
5. Raw Hybrid plus BM25, if lexical coverage is a concern.

Measure MRR@10, Hit@1, Hit@3, Recall@k, nDCG@10, latency, memory and storage. Multi-vector scoring is a separate late-interaction signal, not the same as a cross-encoder.

## 11. Limitations

- Small corpora and 150 queries per scenario; results may not generalize to larger or different datasets.
- Weight selection and evaluation on the same queries can overestimate performance. Tune on validation data and report on held-out test data.
- Verify identical query IDs, corpus IDs, relevance labels, score arrays, tie handling and candidate sets across methods.
- Report paired uncertainty estimates or bootstrap confidence intervals before interpreting small differences as meaningful.
- MRR and Hit metrics do not measure answer quality or end-to-end RAG performance.

## 12. Conclusion

Raw Hybrid is the strongest observed baseline in this experiment. Dense retrieval provides robust cross-lingual performance; sparse matching contributes most in same-language settings. Min-max normalization and RRF underperform in this implementation, particularly across languages. Further experiments should prioritize controlled reranking and independent validation.
