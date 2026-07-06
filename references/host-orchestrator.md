# Host Orchestrator

Use `scripts/host_orchestrator.py` when the workflow must be enforced by a supervising host instead of trusted to a worker agent.

The orchestrator is platform-neutral. It does not call Kimi, Codex, Claude, or any other model by itself. It writes the exact brief that a host should send to the next worker, runs the local protocol gates, and refuses to advance when evidence is missing.

## Commands

Run commands from the skill root:

```bash
python scripts/host_orchestrator.py status --case-root <case-root> --refresh
python scripts/host_orchestrator.py next --case-root <case-root> --out <case-root>/audit/next_brief.md
python scripts/host_orchestrator.py gate --case-root <case-root>
python scripts/host_orchestrator.py repair --case-root <case-root> --out <case-root>/audit/repair_brief.md
python scripts/host_orchestrator.py advance --case-root <case-root>
```

State is stored in:

```text
<case-root>/audit/orchestration_state.json
```

## Host Loop

1. Host runs `status --refresh`.
2. If `allowed_action` is `next`, Host runs `next`, sends the generated brief to exactly one worker role, and waits for files.
3. If the current stage has a gate, Host runs `gate`.
4. If the gate passes, Host runs `advance`.
5. If the gate fails, Host runs `repair`, sends only the repair brief, and waits for corrected files.
6. Host repeats until final gate passes or repair attempts are exhausted.

The Host loop is automatic. A normal stage boundary is not a reason to ask the human user whether to continue. Ask the human only when there is a real blocker: missing input, missing permission, unavailable tool, impossible full execution, or exhausted repair attempts.

## Non-Waivable Boundaries

- Workers do not decide stage advancement.
- Workers do not receive later-stage instructions early.
- Workers do not interpret failed gates as acceptable.
- A worker that receives a Host brief is a leaf worker. It must not start nested agents, AgentSwarm, background delegates, or another model thread from inside that brief.
- If a brief requires Worker A/B or task writers and the supervising Host did not dispatch those roles as separate external workers, the receiving worker must simulate them sequentially in the same run and leave separate audit records.
- "Return control to Host" means the supervising Host process continues automatically; it does not mean asking the human user to approve the next normal stage.
- Host does not generate the next-stage brief until the current stage is proven.
- Failed gates generate repair briefs, not permission to continue.

## Repair Policy

The default repair limit is three attempts per gate stage. After that, the orchestrator marks the state as blocked and writes a blocked brief. A human or supervising host must then decide whether to relax scope, add missing inputs, or restart from an earlier stage.

## External Agents

For agents with shell/file access, send the generated brief and tell the agent to write outputs into the case root.

For agents without shell/file access, send the brief plus the required input snippets. The host must materialize the returned artifacts into the case root and then run the gate locally.

Do not depend on waking an old worker thread. Treat workers as replaceable. A repair brief can be sent to the same agent, a new agent, or a human, but the host state remains authoritative.
