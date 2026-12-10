# AGU26 benchmark results

This directory contains the public projections of the benchmark artifacts from December 1, 2026. The experiments are implemented in `../../RAG_Pipeline.ipynb` and `../../RAG_Pipeline_MCP_Evaluation.ipynb`.

## Experimental design

Nine questions were evaluated across four baseline configurations (top-down RAG, bottom-up RAG, adaptive hybrid RAG, and GPT with web search), yielding 36 observations. Three additional configurations enrich the RAG approaches with MCP tools, yielding 27 selected observations from 29 MCP attempts. The combined design contains 63 selected observations. The common clean sample for the MCP comparison contains eight questions; pairwise and baseline summaries should be interpreted using their own reported sample counts.

The MCP experiment reuses the original retrieval context and upstream costs. Its new answer-generation/enrichment time was measured, but total MCP pipeline latency was reconstructed from the original upstream time and the new generation time, rather than measured end to end in a fresh execution.

## Files

- `efficiency/`: question bank, baseline metrics, assessment template, and public manifest.
- `mcp_ablation/`: question bank, MCP metrics, assessment template, and public manifest.
- `all_comparison_answers_public.json`: selected answer records from both phases, projected to remove raw retrieval context, API traces, and internal tool logs.

The public manifests preserve experimental settings and correction identifiers but omit private diagnostics and archive paths. Their original hashes identify the unmodified private artifacts, not the public projections. The assessment templates are included as templates; completed assessments are not implied.

## Execution corrections

Three Q05 observations (adaptive hybrid RAG, bottom-up RAG with MCP, and adaptive hybrid RAG with MCP) were re-executed following technical execution problems. The replacement observations were retained for adaptive hybrid RAG and bottom-up RAG with MCP. For adaptive hybrid RAG with MCP, both attempts exhibited tool errors, and the original observation was retained with its error status. Consequently, Q05 was excluded from the common clean efficiency comparison but remains in the complete set of 63 selected observations. The original observations, replacement attempts, detailed correction records, and incident-specific recovery scripts are preserved in the private experimental archive. These recovery scripts are not required for a fresh benchmark run.

## Reproduction and data availability

The notebooks are distributed without stored execution outputs. Configure the database, model API credentials, and, where applicable, the read-only MCP services and authorized local publication corpus before execution. Run the baseline notebook first; then configure the MCP notebook to use the full private baseline outputs from that execution. The public answer export is not a substitute for the original `benchmark_results.json` required for controlled replay. Raw context blocks, detailed tool logs, private publication catalogs, and correction archives are not distributed here. Model responses, token usage, and latency may differ on subsequent runs.

For an independent new execution, assign a new `RUN_ID`
in the baseline notebook and configure `BASE_DIR` and
`RUN_LABEL` in the MCP notebook accordingly. Reusing
existing run identifiers may resume previous checkpoints
instead of starting a new experiment.
