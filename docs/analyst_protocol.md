# Analyst Protocol

The default daily note is deterministic evidence-bound interpretation. It is not described as ChatGPT, an independent reviewer or parity with a professional research service.

For optional generative synthesis configure both `BUBBLE_BOT_ANALYST_COMMAND` and `BUBBLE_BOT_REVIEWER_COMMAND`. No provider, API key, billing or external transfer is enabled by installation. Each trusted configured command receives a JSON object on stdin and must return a single JSON object on stdout. There is no shell expansion.

The analyst receives only the public fact pack and repository-controlled analytical instructions. It does not receive account balances, actual personal holdings, credentials, raw repository files or free-form private user text. Each paragraph must cite fact IDs; all numeric claims must use `[[fact_id]]` tokens. Unsupported numbers, URLs, references and empty sections are rejected. A separate reviewer receives those facts and the proposed note, and returns `approved` and `issues`. Rejection or provider failure retains the grounded local note.

Schema and numeric checks cannot prove prose is correct. Model review is not human verification. The complete selected note, evidence hash, mode and reviewer result are archived. The daily report links primary numeric sources and retains the distinctions between market observations, reported claims and analyst inferences.

Required distinctions: technology success versus investor returns; customer cash receipts versus imputed internal usage; revenue versus cash returns; cash capex versus lease commitments; corporate versus project finance; revised current data versus original vintage; structural vulnerability versus rollover; historical resemblance versus forecast confidence.
