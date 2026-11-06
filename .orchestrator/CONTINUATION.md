# Automatic continuation

Start: `bash .orchestrator/codex_goal_loop.sh`. One workspace writer; do not run alongside an interactive implementation agent. Logs: `.orchestrator/codex_reports/logs/supervisor.log`; atomic state beside log as `.log.state.json`.

Uses installed Codex CLI and its existing account login. Implements documented JSON thread IDs and `codex exec resume SESSION_ID`: https://developers.openai.com/codex/noninteractive/ . Never reads or prints account credentials.

Default model follows CLI config; on explicit model-unavailable errors, falls back to gpt-6.1-terra then gpt-6-astra (override CODEX_FALLBACK_MODELS comma list). Account usage/rate limit waits18000 seconds before same-thread resume. All model choices unavailable also waits18000 seconds. Machine must remain awake and online; this process cannot wake a powered-off computer. Other errors retain checkpoint and exit for diagnosis.

Stop: create `.orchestrator/CODEX_STOP`; preserves state, stops owned child process. Restart after explicitly removing that marker. Completion marker is `codex_reports/GOAL_DONE`; concrete external human gate is `NEEDS_OWNER`. Neither is a generic permission request.

Optional CODEX_MODEL/CODEX_EFFORT, CODEX_RETRY_WAIT (seconds), CODEX_MAX_HOURS/CODEX_MAX_ITERS (0 unlimited). Do not shorten owner-requested five-hour limit in real runs. Single-task entry point: `bash .orchestrator/codex_run.sh TASK LOG [sandbox]`.

Crash recovery: each attempt offset and model-chain identity are persisted before spawn.
After a killed supervisor's child releases the inherited lock, restart parses the unfinished
attempt log before launching another CLI. A recovered account limit resumes its exact thread
no earlier than five hours after the last attempt log write (conservative if later output exists).
Unknown crashed outcomes stop with exit70 for diagnosis. Changing preferred/fallback models resets
the saved chain index. Subprocess regression evidence: `var/supervisor-crash-tests.log` (9 passed).
