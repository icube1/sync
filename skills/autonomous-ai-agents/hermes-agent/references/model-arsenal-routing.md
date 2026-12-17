# Routing a small model arsenal across subagents

Use when the user asks how to split/delegate work across their models ("can I fan out subagents with only these models?", "how do I optimize my setup?"). Audit the live install first — advising from the model catalog alone produces wrong recommendations.

## Audit (every item, before advising)

1. **Config in one read:** `sed -n '1,400p' $HERMES_HOME/config.yaml` and note `model.*`, `delegation.*`, `moa.*`, `auxiliary.*`, `plugins.enabled`, `local_runtime`.
2. **Local models actually on disk:** `ls -lh $HERMES_HOME/models/*.gguf`. Hermes' managed llama.cpp serves this directory in router mode; the model id used in config/MoA is the file basename minus `.gguf` (e.g. `Qwen3.5-4B-UD-Q8_K_XL`). A name in config with no matching file is a dead route — check before praising the setup.
3. **What was really served:** `tail -40 $HERMES_HOME/logs/llama-server.log` — `proxying request to model <id>` and `unload: stopping model instance` show router behaviour and which model was resident. `curl -s 127.0.0.1:8080/v1/models` returning empty when idle is normal, not a broken setup.
4. **Cloud keys that exist:** `grep -o '^[A-Z_]*=' $HERMES_HOME/.env`, plus `auth.json` (`active_provider`, OAuth entries). Every provider referenced in config needs a key; a `moa.aggregator` on a provider with no key silently makes MoA unusable.
5. **Hardware:** `nvidia-smi --query-gpu=name,memory.total --format=csv` and total RAM. This alone decides how many local subagents can run concurrently — don't advise parallelism before you have it.
6. **Aux slot reality:** `grep 'Auxiliary .*auto-detect' $HERMES_HOME/logs/agent.log` — with nothing configured, every aux task (title_generation, approval, vision, compression, session_search, kanban_decomposer, mcp, background_review) resolves to the main cloud model. Most take `auxiliary.<task>.{provider,model}`; the review agent is `auxiliary.background_review.{provider,model,max_input_tokens}` (`max_input_tokens <= 0` disables it).
7. **Actual spend per task** — see "Cost audit" below. Do not recommend a model swap before this read.

## Diagnosis patterns (say these plainly)

- `delegation.model` == `model.default` → subagents buy context isolation only, zero model diversity. This is the most common "why isn't delegation helping" answer.
- `moa.enabled: true` with an aggregator provider that has no credentials, or the same model listed twice as reference models → fan-out latency for no diversity. Recommend fixing (aggregator on a live provider, refs = two genuinely different models) or disabling.
- All aux slots on the cloud main model while a small local model idles → cheapest win in the whole config.
- A larger GGUF sitting on disk that config never references → unused capability; call it out.
- "Is cloud generation free?" → check it, don't agree. `granted_balance` (promo credits) and `topped_up_balance` (the user's money) are different facts: paid-but-cheap still means money is moving, and the advice changes with it.
- Tiny aux slots (title_generation, approval) cost fractions of a cent — proposing a sub-1B model for them is a non-answer. The spend that matters is main-context re-reads plus `background_review`.

## Cost audit before shrinking a model

"Move it to a smaller/local model" is wrong advice without numbers. Two reads settle it:

```bash
# 1) cost per model per task — the split is the point
python - <<'EOF'
import sqlite3, os
c = sqlite3.connect(os.path.join(os.environ.get('HERMES_HOME', os.path.expanduser('~/.hermes')), 'state.db'))
for r in c.execute("select model, coalesce(nullif(task,''),'main'), sum(api_call_count), sum(output_tokens), round(sum(estimated_cost_usd),4) from session_model_usage group by 1,2 order by 5 desc limit 15"): print(r)
EOF
# 2) is the cloud actually free? (DeepSeek shape)
source <(grep -E "^DEEPSEEK_API_KEY=" "$HERMES_HOME/.env") && curl -s https://api.deepseek.com/user/balance -H "Authorization: Bearer $DEEPSEEK_API_KEY"
```

`session_model_usage` carries `model`, `task` (`main`, `background_review`, `approval`, `title_generation`, `compression`, …), call/token counts and `estimated_cost_usd`. A grand total alone hides the shape of the spend; the per-task split is what makes the recommendation.

Rules that follow from the numbers:

- **Aux noise stays noise.** Title generation is a few output tokens per session — hundredths of a cent over the entire install. Shrinking it to a 0.5–0.6B model saves nothing and pays router load time on every call. Quantify first; shrink only slots with real volume.
- **`background_review` is the aux slot that actually costs** (double-digit percent of cloud spend). Route it to the local coder model long before touching titles, and note it runs in the background so local latency is usually acceptable.
- **Main-context cache reads dominate.** If the user wants a big cut, the lever is context size / compression hygiene, not swapping models for stamps of work.
- **The managed local catalog is frontier-only.** `hermes_cli/local_runtime/catalog.json` ships 27B+ entries; a sub-1B model is not downloadable from it — it has to be dropped into `$HERMES_HOME/models/` as a gguf and is picked up by router autoload. Say that instead of naming a model that is not available.
- **Keep `compression` on a strong model** regardless of the numbers — lossy summarization by a small model degrades every later turn.

## Roles, not "smart/dumb"

Map each model to a job class, and present it as a route table:

| Route | Model class | Job |
|---|---|---|
| `quick` | small local (4B-ish) | grunt work: read/grep, summaries, extraction, renames, formatting |
| `code` | local coder (9B-ish) | code edits in a worktree, running tests, offline work |
| `think` | strong cloud | decomposition, review, hard debugging, adversarial verification |
| `default` | cheap cloud | everyday work + wide parallel fan-out |

## Constraints that decide the parallelism answer

- Managed llama.cpp runs in **router mode with autoload**: one server, models loaded on demand, unloaded when idle. Two local models must fit VRAM *together with their KV cache* to run at the same time — e.g. 4B-Q8 (~5.6 GB) plus 9B-Q4 (~5.4 GB) does not coexist on a 12 GB card. Therefore: **local children sequentially, wide `max_concurrent_children` only on cloud routes.**
- Small local models flail with a large toolset. Give local children narrow goals with explicit absolute paths and exact commands; never assign planning or review to the small model.
- First call to a local model pays router load time (tens of seconds). Anything latency-sensitive (an aux slot on every turn) should stay on cloud.
- Keep `compression` on a strong model even when moving other aux slots local — lossy context summarization by a 4B degrades everything downstream.

## Applying model routes (advanced-delegation plugin)

Needs core >= 0.22.5; installed per profile. Check `plugins.enabled` for `advanced-delegation` and `delegation.backend`:

```bash
hermes delegation config --show            # current mode + routes
hermes config set delegation.backend model_map
hermes config set delegation.backends.model_map.options '[{name: quick, description: "Grunt work: read, grep, summarize, extract JSON.", provider: llamacpp, model: <gguf-basename>}, {name: think, description: "Hard reasoning, review, debugging.", provider: deepseek, model: deepseek-v4-pro}]'
hermes config set delegation.backends.model_map.default quick   # or omit: unrouted tasks use the parent's model
```

Route keys: `name`, `description`, `model`, `provider` and/or `base_url`, optional `reasoning_effort`, `service_tier`, `fallback_providers`. Only names + descriptions reach the model — it cannot invent a provider.

Mode changes apply to the **next session**; `/delegation <mode> --now` rebuilds the running chat's tools at the cost of one prompt-cache break. In `model_map`/`profile_routes` modes the `delegation.model`/`delegation.provider` keys are inactive — don't promise a fallback that no longer applies.

## Closing move

Offer to apply the config (routes, aux slots, MoA fix) with `hermes config set`, and say when it takes effect (next session unless `--now`). Verify afterwards with `hermes delegation config --show` rather than trusting the write.
