# Polymind Manual Testing Guide

Feature-by-feature manual QA for **polymind 0.3.0**.

Use this guide to verify the CLI, hardware/runtime pipeline, model management,
skills, MCP, agent tool calling, approvals, memory, sessions, and compaction
on your own machine.

- **Last verified:** 2026-12-14
- **Verified on:** Linux, Python 3.12, 3 installed GGUF models, NVIDIA Quadro T1000
- **Test suite at the time of writing:** `421 passed` (Python) + 17 Rust tests

Legend:

| Symbol | Meaning |
|--------|---------|
| ✅ | Verified during the manual run that produced this guide |
| ▶ | Interactive or expensive; run it yourself and check the expected result |
| ⚠ | Requires extra setup, network access, or can modify data |

---

## Will merging to `main` publish to PyPI?

**Yes, with conditions.** The workflow at `.github/workflows/release.yml` runs
on every push to `main`:

1. **Test** on Python 3.12 and 3.13 (lint, format check, pytest).
2. **Build** the sdist and wheel with `uv build`.
3. **Release** creates tag `v<version>` and a GitHub Release.
4. **Publish** uploads the built artifacts to PyPI.

The release job is skipped when tag `v<version>` already exists. The version
comes from `pyproject.toml`, currently `0.3.0`.

At the time of writing:

```text
pyproject.toml version : 0.3.0
local/remote tag       : v0.3.0 does not exist
latest PyPI version    : 0.1.2
```

So merging this branch to `main` will attempt to publish `0.3.0` to PyPI.

### Required one-time setup

Publishing uses PyPI Trusted Publishing (`id-token: write`), not a stored API
token. On PyPI, the project must have a trusted publisher configured with:

```text
Owner:            AnkithMall
Repository:       polymind
Workflow name:    release.yml
Environment:      (leave blank)
```

If that is not configured, tests and the GitHub Release still succeed but the
`Publish to PyPI` step fails with a trusted-publisher error.

### Check before merging

```bash
cd /polymind/polymind

# Version that will be published
uv run python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"

# Tag must not exist, otherwise the release is skipped
git tag --list 'v0.3.0'
git ls-remote --tags origin 'v0.3.0'

# Current PyPI state
curl -fsSL https://pypi.org/pypi/polymind-ai/json | \
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["info"]["version"])'
```

### Important release rules

- Every published merge needs a **new version**. If `v0.3.0` exists, the
  workflow intentionally skips the release.
- If the version is already on PyPI but the tag is missing, the PyPI upload
  fails. Bump the version before merging.
- A pull request to `main` runs the test job only; build/release/publish are
  gated to pushes on `main`.
- Check the Actions run after merging, then verify:

```bash
curl -fsSL https://pypi.org/pypi/polymind-ai/json | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])'

uv tool install polymind-ai==0.3.0
polymind --help
```

---

## 0. Test setup

Use a disposable artifact directory so destructive tests cannot touch your
real `.polymind/` data.

```bash
cd /polymind/polymind

export PM_QA=/tmp/polymind-manual
rm -rf "$PM_QA"
mkdir -p "$PM_QA"

# Keep the existing model registry/hardware/runtime profiles visible.
cp .polymind/hardware.yaml .polymind/runtime.yaml .polymind/registry.yaml "$PM_QA"/
cp .polymind/confidence.yaml .polymind/polymind.yaml "$PM_QA"/ 2>/dev/null || true

export POLYMIND_ARTIFACT_DIR="$PM_QA"
```

Set a model ID for the examples below. The examples use model `2`; replace it
with any ID from `polymind model list`.

```bash
polymind model list
export QA_MODEL=2
```

Run the baseline checks:

```bash
polymind --help
polymind doctor
polymind model list
polymind hardware show
polymind pipeline status
polymind confidence show
polymind skills status
polymind skills agents
polymind demo status
polymind config show
```

Expected: `doctor` reports all checks passed, `skills status` reports the
10 built-in tools, and `skills agents` lists any `SKILL.md` packages.

> The tests below use `POLYMIND_ARTIFACT_DIR` for isolation. To test your real
> project-local memory/session, `unset POLYMIND_ARTIFACT_DIR` first.

---

## 1. Model management

### 1.1 Search Hugging Face ✅

```bash
polymind model search "tinyllama" --limit 3
polymind model search "qwen" --quant Q4_K_M --max-size 4GiB --sort downloads
```

Expected: a ranked table with repository, quantization, size, VRAM/RAM
compatibility, and filenames. `★` marks likely-compatible files.

### 1.2 Download, list, scan, delete ✅

Use the 1.13 MiB test model to keep this fast.

```bash
polymind model download ggml-org/tiny-llamas stories260K.gguf
polymind model list
polymind model scan --directory "$PM_QA/models"
polymind model delete 5 --force   # use the ID printed by download
```

Expected:

```text
Download complete.
Model ID: 5
...
Deleted file: .../stories260K.gguf
Removed from registry (ID: 5)
```

### 1.3 Migrate ▶

```bash
mkdir -p /tmp/polymind-legacy-models
polymind model migrate --source /tmp/polymind-legacy-models
```

Expected: no changes when the directory has no GGUF files. To test migration,
copy a GGUF file there first and confirm it moves into `$PM_QA/models` and is
registered. Use `--force` only in a disposable artifact directory.

---

## 2. Hardware scanning

### 2.1 Scan, show, validate ✅

```bash
polymind hardware scan
polymind hardware show
polymind hardware validate
```

Expected: `hardware.yaml` is written, `show` lists CPU cores, RAM, GPUs, VRAM,
backend, and selected GPU, and `validate` reports the profile is valid.

> Running `hardware scan` again can change the hardware fingerprint. Existing
> runtime profiles may then report a mismatch until `runtime optimize` is
> re-run. This is expected.

---

## 3. Runtime optimization

### 3.1 Show and validate ✅

```bash
polymind runtime show -m "$QA_MODEL"
polymind runtime validate -m "$QA_MODEL"
```

Expected: profile status, GPU placement, context/batch/threads, benchmark
speed, memory usage, and fingerprint validation.

### 3.2 Optimize ▶

This benchmarks real inference and can take several minutes.

```bash
polymind runtime optimize -m "$QA_MODEL" --workload interactive --verbose
polymind runtime optimize --all --workload long_context
```

Expected: candidates are generated, infeasible ones filtered, real inference
is benchmarked, and the best safe configuration is written to `runtime.yaml`.
Re-run `runtime show` and `runtime validate` afterward.

### 3.3 Plain chat ▶

```bash
polymind runtime run -m "$QA_MODEL"
```

Type a prompt, then `/exit`.

Expected: streamed plain chat with no tools. For agent mode, see section 8.

---

## 4. Pipelines and confidence scoring

### 4.1 Status and suggestions ✅

```bash
polymind pipeline status
polymind pipeline suggest
```

Expected: installed models with size/quantization, and top-3 recommendations
for decomposer, generator, regenerator, and judge roles.

### 4.2 Quick single-model prompt ✅

```bash
polymind pipeline quick "What is 2+2? Reply with just the number." -m "$QA_MODEL"
```

Expected: a direct model response (`4`) with no decomposition.

### 4.3 Full pipeline ✅

```bash
polymind pipeline run "What is 2+2? Reply with just the number." \
  --decomposer "$QA_MODEL" \
  --generator "$QA_MODEL" \
  --regenerator "$QA_MODEL" \
  --judge "$QA_MODEL" \
  --no-regenerate \
  --json
```

Expected: JSON with `response`, `tasks`, `task_groups`, `overall_score`,
`models_used`, and timing. Remove `--no-regenerate` to test synthesis.

If the command reports missing artifacts, either let it run the setup steps or
copy `confidence.yaml` into `$PM_QA` as shown in section 0.

### 4.4 Confidence scoring ▶

```bash
polymind confidence domains
polymind confidence show -m "$QA_MODEL" --explain
polymind confidence show -m "$QA_MODEL" -d mathematics --json
```

Expected: domain/suite/question counts, per-domain scores, and the scoring
glossary.

Compute or reset scores only in a disposable directory:

```bash
polymind confidence compute -m "$QA_MODEL" -d mathematics
polymind confidence compute -m "$QA_MODEL" -d mathematics --force
polymind confidence reset -m "$QA_MODEL" --force
```

`compute` runs real inference against the suite, so it can take a while.
`reset` deletes computed scores.

---

## 5. Domains and suites (CRUD)

All commands below were verified against `$PM_QA`. They are safe there and
will not touch your real domains.

```bash
# Create
polymind domain create manual-smoke \
  --name "Manual Smoke" \
  --description "Temporary manual QA domain"

polymind suite create manual-smoke \
  --suite-id basics \
  --name "Basics" \
  --description "Basic manual checks" \
  --difficulty easy

polymind suite add-question manual-smoke basics \
  --question-id q1 \
  --prompt "What is 2+2?" \
  --expected "4" \
  --evaluation keyword_match \
  --keywords "4,four"

# Read
polymind suite list manual-smoke
polymind suite show basics -d manual-smoke
polymind domain show manual-smoke

# Update
polymind suite edit basics --domain manual-smoke \
  --name "Basics Renamed" --difficulty medium
polymind suite edit-question manual-smoke basics q1 \
  --prompt "What is 3+3?" --expected "6"

# Export / import
polymind domain export manual-smoke -o /tmp/manual-smoke.yaml
polymind domain delete manual-smoke --force
polymind domain import /tmp/manual-smoke.yaml
polymind domain show manual-smoke

# Remove question, suite, domain
polymind suite remove-question manual-smoke basics q1 --force
polymind suite delete manual-smoke basics --force
polymind domain delete manual-smoke --force
```

Expected: each command prints a confirmation; export produces YAML with the
suite and question; import restores it; delete removes it.

### Demo domains ✅

```bash
polymind demo status
polymind demo seed
polymind demo status
polymind demo seed --reset
```

Expected: `seed` creates `frontend`, `backend`, `system-design`,
`architecture`, and `cybersecurity` with 3 suites each. `--reset` deletes all
custom domains first, so use it only in a disposable artifact directory.

---

## 6. Configuration

### 6.1 Show, get, set ✅

```bash
polymind config show
polymind config show --raw
polymind config get POLYMIND_ARTIFACT_DIR
polymind config get HF_TOKEN
polymind config get runtime.2.gpu_layers
polymind config get runtime.2.context_size
```

Expected: resolved paths, environment values, per-model runtime configs, and
artifact files. Unset environment values print `(not set)`. Replace the `.2`
in the `runtime.*` keys with your `$QA_MODEL` ID.

Set runtime values only in a disposable directory:

```bash
polymind config set runtime.2.context_size 8192
polymind config get runtime.2.context_size
polymind config set runtime.2.context_size 4096
```

### 6.2 Logging and pipeline config ✅

```bash
polymind config logging
polymind config logging --raw
polymind config logging-set max_age_days 9
polymind config pipeline
polymind config pipeline --raw
polymind config pipeline-set max_concurrent 3
```

Expected: values update in `$PM_QA/polymind.yaml`, and the show commands
reflect the new values.

### 6.3 Edit ▶

```bash
EDITOR=nano polymind config edit
EDITOR=nano polymind config edit --file hardware
EDITOR=nano polymind config edit --file registry
```

Expected: the selected YAML opens in `$EDITOR` / `$VISUAL`.

---

## 7. Skills and tools

### 7.1 List, show, status ✅

```bash
polymind skills list
polymind skills list --all
polymind skills list --source builtin
polymind skills show read_file
polymind skills status
```

Expected: 10 built-in tools. `show` lists description, permissions,
parameters, examples, timeout, and approval requirement.

### 7.2 Direct tool tests (no model) ✅

These bypass the agent loop and are the quickest way to verify each tool.

```bash
mkdir -p /tmp/polymind-manual-files
printf 'alpha\nbeta\ngamma\n' > /tmp/polymind-manual-files/sample.txt

polymind skills test list_dir \
  --args '{"path":"/tmp/polymind-manual-files"}'

polymind skills test write_file \
  --args '{"path":"/tmp/polymind-manual-files/written.txt","content":"written by skill test\n"}'

polymind skills test read_file \
  --args '{"path":"/tmp/polymind-manual-files/written.txt"}'

polymind skills test view_file \
  --args '{"path":"/tmp/polymind-manual-files/sample.txt","start_line":2,"end_line":3}'

polymind skills test search_files \
  --args '{"path":"/tmp/polymind-manual-files","content":"beta"}'

polymind skills test edit_file \
  --args '{"path":"/tmp/polymind-manual-files/written.txt","old_text":"written by skill test","new_text":"edited by skill test"}'

polymind skills test shell \
  --args '{"command":"printf manual-shell-ok","workdir":"/tmp/polymind-manual-files"}'

polymind skills test python_exec \
  --args '{"code":"print(\"manual-python-ok\")"}'
```

Expected outputs:

| Tool | Expected |
|------|----------|
| `list_dir` | `sample.txt (17B)` |
| `write_file` | `File written: ...written.txt (22 bytes)` |
| `read_file` | the file content |
| `view_file` | numbered lines `2 │ beta`, `3 │ gamma` |
| `search_files` | `sample.txt:2: beta` |
| `edit_file` | `Edited ...written.txt` |
| `shell` | `manual-shell-ok` |
| `python_exec` | `manual-python-ok` |

`web_fetch` is blocked by the direct-test sandbox because network access is
off:

```bash
polymind skills test web_fetch --args '{"url":"https://example.com"}'
# Error: Network access is disabled by the sandbox policy
```

Test web access through the agent with `--network` in section 8.

Sandbox escape check:

```bash
polymind skills test read_file --args '{"path":"/etc/passwd"}'
# Error: Path '/etc/passwd' is outside the allowed directories
```

### 7.3 Enable and disable ✅

```bash
polymind skills disable web_fetch
polymind skills list | grep web_fetch        # no output
polymind skills list --all | grep web_fetch # shows disabled
polymind skills enable web_fetch
```

### 7.4 Install a Python tool skill ✅

Create `/tmp/hello_skill.py`:

```python
from polymind.core.skills.base import Skill
from polymind.core.skills.types import SkillManifest, SkillParam, SkillResult


class HelloSkill(Skill):
    def manifest(self) -> SkillManifest:
        return SkillManifest(
            name="hello_manual",
            description="Return a greeting for manual QA.",
            params=[
                SkillParam(
                    name="name",
                    type="string",
                    description="Name to greet",
                    required=False,
                    default="world",
                )
            ],
        )

    def execute(self, ctx, **kwargs) -> SkillResult:
        return SkillResult(success=True, output=f"Hello, {kwargs.get('name') or 'world'}!")
```

Install and test:

```bash
polymind skills install /tmp/hello_skill.py
polymind skills list --source user
polymind skills test hello_manual --args '{"name":"QA"}'
# Hello, QA!
```

### 7.5 Install a YAML tool skill ✅

A YAML skill is a manifest plus a Python handler in the same directory. Install
the directory; polymind places the files directly in the skills directory and
does not report the handler as a broken skill:

```bash
mkdir -p /tmp/polymind-yaml-skill

cat > /tmp/polymind-yaml-skill/echo_skill.yaml <<'YAML'
name: echo_manual
description: Echo a message back for manual QA.
handler: echo_handler.py
params:
  - name: text
    type: string
    description: Text to echo
    required: true
YAML

cat > /tmp/polymind-yaml-skill/echo_handler.py <<'PY'
def execute(ctx, **kwargs):
    from polymind.core.skills.types import SkillResult
    return SkillResult(success=True, output=str(kwargs.get("text", "")))
PY

polymind skills install /tmp/polymind-yaml-skill
polymind skills list --source user
polymind skills test echo_manual --args '{"text":"yaml-skill-ok"}'
# yaml-skill-ok
```

Expected: `Skill installed to .../skills`, `echo_manual` appears in the user
skill list, and the test prints `yaml-skill-ok`. The handler module is loaded
through the manifest, not treated as a standalone skill.

---

## 8. Agent: tools, modes, approvals, sandbox

Set the test working directory so file tools have small, predictable inputs:

```bash
export QA_DIR=/tmp/polymind-agent
rm -rf "$QA_DIR"
mkdir -p "$QA_DIR"
printf 'alpha\nbeta\ngamma\n' > "$QA_DIR/sample.txt"
cd "$QA_DIR"
```

Use `--no-memory` for the tool tests so saved notes do not affect results.

### 8.1 Prompt-mode tool call ✅

Works with any chat model.

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 4 \
  --approve --read-only --no-memory \
  "Use the list_dir tool on the current directory. Then reply with only the file names."
```

Expected: a `list_dir` step followed by `sample.txt` in the response.
Verified above with Qwen3-Coder in 42 seconds.

### 8.2 Native tool call ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode native --max-steps 3 \
  --approve --read-only --no-memory --json \
  "Use read_file to read sample.txt and reply with its second line."
```

Expected: JSON with `steps`, `tools_used`, `response`, `duration_s`, and
`success`. Native-capable models emit OpenAI-style `tool_calls`; the result
should mention `beta`.

### 8.3 Auto mode / fallback ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode auto --max-steps 3 \
  --approve --read-only --no-memory \
  "Use list_dir on the current directory and reply with the file names."
```

Expected: `tools: auto` in the banner. Native function calling is attempted
first; if the chat template rejects tools, the provider permanently disables
native mode and the agent falls back to the prompt protocol.

### 8.4 Tools off ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 --no-memory \
  "Without using tools, reply with exactly NO-TOOLS-OK."
```

Expected: `tools: off`; no tool steps; response `NO-TOOLS-OK`.

### 8.5 Tool prompts

Run these individually or combine them into one multi-step request:

| Feature | Prompt |
|---------|--------|
| `read_file` | `Use read_file to read sample.txt and reply with the second line.` |
| `write_file` | `Use write_file to create output/hello.txt containing exactly "hello from polymind".` |
| `edit_file` | `Use edit_file to replace "hello from polymind" with "hello again" in output/hello.txt.` |
| `list_dir` | `Use list_dir with the pattern "*.txt" in the current directory.` |
| `search_files` | `Use search_files to find which files contain the word "beta".` |
| `view_file` | `Use view_file to show lines 1-2 of sample.txt.` |
| `shell` | `Use the shell tool to run printf 'shell-ok' and report the output.` |
| `python_exec` | `Use python_exec to compute 17 * 23 and print the result.` |
| `web_fetch` | `Use web_fetch to fetch https://example.com and quote its h1 heading.` |
| `skill` | `Use the skill tool to load qa-demo, then follow its instructions.` |
| MCP tool | `Use mcp__fake__echo to echo "agent-mcp-ok".` |

Add `--approve` for write/shell/python/network tools, or approve interactively.
`web_fetch` also needs `--network`. The `skill` and MCP rows require the setup
in sections 9 and 10.

### 8.6 Approvals ✅

Run a write request **without** `--approve`:

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 3 --no-memory \
  "Use write_file to create approval-test.txt containing exactly hello. Then reply done."
```

Expected: the agent prints the tool name, `fs_write` permission, JSON
arguments, and `Allow? [y]es / [n]o / [a]lways`. Answer `n` to deny. If the
model retries with `shell` or `python_exec`, each also prompts.

- `y` allows this call.
- `a` allows this tool for the rest of the session.
- `n` denies and returns an error observation to the model.

`--approve` auto-approves all tools for the run.

### 8.7 Read-only and sandbox ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 3 \
  --approve --read-only --no-memory \
  "Use write_file to create blocked.txt containing no. If it fails, explain why."
```

Expected: `Permission denied: 'write_file' requires fs_write, which is disabled
by the sandbox policy.` `shell` and `python_exec` are also denied in read-only
mode. Paths outside the allowed roots (`cwd`, `$HOME`, `/tmp`) are rejected.

### 8.8 Network toggle ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 2 \
  --approve --network --no-memory \
  "Use web_fetch to fetch https://example.com and reply with only the page heading."
```

Expected: `Example Domain`. Without `--network`, expect the sandbox network
error. Inside the REPL, toggle with `/network`.

### 8.9 Max steps and failure handling ✅

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 1 \
  --approve --read-only --no-memory --json \
  "Read sample.txt, then create a summary file, then verify it."
```

Expected: JSON with `"success": false`, `"error": "Max steps reached"`, and
the steps completed so far. Without `--json`, the command exits non-zero.

### 8.10 Working directory ✅

```bash
cd /tmp/polymind-agent
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 2 \
  --approve --read-only --no-memory \
  "List the current directory and reply with the filenames."
```

Expected: tools resolve relative paths against the current directory. Use
`-C /path` (or `--working-dir`) to override.

### 8.11 JSON and verbose ✅

```bash
polymind agent -m "$QA_MODEL" "List Python files" --json --approve \
  --tool-mode prompt --no-memory
polymind agent -m "$QA_MODEL" "List Python files" --verbose --approve \
  --tool-mode prompt --no-memory
```

- `--json`: machine-readable result; banners and model logs are suppressed.
- `--verbose`: shows model thoughts, full tool output, and timing.

---

## 9. SKILL.md packages and progressive disclosure

### 9.1 Discovery ✅

```bash
polymind skills agents
polymind skills agents --json
polymind skills agents --verbose
polymind skills show brag
```

Expected: discovered packages with name, description, source, and directory.
`--verbose` shows discovery issues. Discovery roots:

```text
$POLYMIND_SKILLS_DIR
<project>/.agents/skills/<name>/SKILL.md
<project>/.polymind/skills/<name>/SKILL.md
<artifact-dir>/skills/<name>/SKILL.md
~/.polymind/skills/<name>/SKILL.md
~/.agents/skills/<name>/SKILL.md
```

Project roots take precedence over user/global roots.

### 9.2 Create a test package ✅

Set up a disposable agent workspace:

```bash
export QA_DIR=/tmp/polymind-agent
mkdir -p "$QA_DIR"
cd "$QA_DIR"
```

Create the package:

```bash
mkdir -p "$QA_DIR/.agents/skills/qa-demo"
cat > "$QA_DIR/.agents/skills/qa-demo/SKILL.md" <<'EOF'
---
name: qa-demo
description: Manual QA skill that checks progressive disclosure.
---

# QA Demo Skill

When asked to run this skill, follow these steps:

1. Reply with the exact sentinel `QA-SKILL-OK`.
2. Do not call any other tool.
EOF

polymind skills agents
polymind skills show qa-demo
polymind skills test skill --args '{"name":"qa-demo"}'
```

Expected: `qa-demo` appears as `project`; `show` prints its body; the `skill`
tool returns the full instructions.

### 9.3 Load through the agent ✅

```bash
cd "$QA_DIR"
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 3 \
  --approve --read-only --no-memory \
  "Use the skill tool to load the qa-demo skill, then follow its instructions exactly."
```

Expected: one `skill({"name": "qa-demo"})` step, then `QA-SKILL-OK`.

Inside the REPL, use `/skills` to list and `/skill qa-demo` (or `/qa-demo`) to
run it. Supporting files load with:

```text
skill(name="brag", file="references/step-1-inspect.md")
```

---

## 10. MCP servers

MCP tools are namespaced as `mcp__<server>__<tool>`.

### 10.1 stdio server ✅

Create a minimal echo server:

```bash
cat > /tmp/qa_mcp_echo.py <<'PY'
import json
import sys


def send(payload):
    print(json.dumps(payload), flush=True)


while True:
    line = sys.stdin.readline()
    if not line:
        break
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        continue

    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:
        continue

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "qa-echo", "version": "1.0"},
        }
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": "echo",
                    "description": "Echo text",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                    },
                }
            ]
        }
    elif method == "tools/call":
        text = message.get("params", {}).get("arguments", {}).get("text", "")
        result = {"content": [{"type": "text", "text": text}]}
    else:
        send({"jsonrpc": "2.0", "id": request_id,
              "error": {"code": -32601, "message": "unknown"}})
        continue

    send({"jsonrpc": "2.0", "id": request_id, "result": result})
PY

polymind skills mcp add fake \
  --command python3 \
  --args '["-u","/tmp/qa_mcp_echo.py"]'

polymind skills mcp list
polymind skills mcp test fake
polymind skills mcp tools fake
polymind skills list --source mcp
polymind skills test mcp__fake__echo --args '{"text":"hello from mcp"}'
```

Expected: one `echo` tool, a successful test connection, and
`hello from mcp`.

Disable and re-enable:

```bash
polymind skills mcp disable fake
polymind skills list --source mcp          # no tools
polymind skills mcp enable fake
```

### 10.2 Agent using an MCP tool ✅

With the server configured:

```bash
polymind agent -m "$QA_MODEL" --tool-mode prompt --max-steps 2 \
  --approve --read-only --no-memory \
  "Use the mcp__fake__echo tool to echo the exact text 'agent-mcp-ok'. Then reply with only the tool output."
```

Expected: one `mcp__fake__echo` step and `agent-mcp-ok`.

Remove the test server:

```bash
polymind skills mcp remove fake
```

### 10.3 HTTP and legacy SSE ✅

These were verified with local fake servers. Use your own MCP endpoint:

```bash
polymind skills mcp add remote \
  --url https://your-server.example/mcp --transport http --timeout 30

polymind skills mcp add legacy \
  --url https://your-server.example/sse --transport sse --timeout 30

polymind skills mcp test remote
polymind skills mcp tools remote
polymind skills mcp test legacy
```

Headers and environment variables are supported:

```bash
polymind skills mcp add auth \
  --url https://your-server.example/mcp \
  --transport http \
  --headers '{"Authorization":"Bearer ${MCP_TOKEN}"}' \
  --env '{"MCP_TOKEN":"secret"}' \
  --requires-approval
```

`--requires-approval` gates every tool from that server behind the approval
prompt.

Remove test servers when done:

```bash
polymind skills mcp list
polymind skills mcp remove remote
polymind skills mcp remove legacy
```

> Automated transport tests live in `tests/test_mcp_transport.py` and use real
> local stdio, HTTP, and SSE servers.

---

## 11. Memory, sessions, and compaction

### 11.1 Slash commands ✅

```bash
polymind agent -m "$QA_MODEL" --session manual-repl
```

Inside the session:

```text
/help
/tools
/skills
/mcp
/session
/remember The manual test sentinel is ORANGE-42
/memory ORANGE
/forget ORANGE-42
/mode prompt
/steps 3
/verbose
/read-only
/network
/history
/compact
/new
/clear
/exit
```

Expected:

- `/remember` prints a memory ID.
- `/memory ORANGE` finds the note.
- `/forget` deletes it.
- `/mode`, `/steps`, `/verbose`, `/read-only`, `/network` update the session.
- `/session` prints ID, turns, summary size, and note count.
- `/new` starts a fresh session and keeps long-term notes.
- `/clear` clears conversation history but keeps notes.

If you created `qa-demo` in section 9, `/skill qa-demo` loads it (or invoke it
directly as `/qa-demo`).

### 11.2 Session persistence and resume ✅

```bash
printf '/remember Session sentinel is BLUE-99\n/session\n/exit\n' | \
  polymind agent -m "$QA_MODEL" --session manual-persist

printf '/session\n/memory BLUE\n/exit\n' | \
  polymind agent -m "$QA_MODEL" --session manual-persist

printf '/session\n/exit\n' | \
  polymind agent -m "$QA_MODEL" --continue
```

Expected: the second run prints `Resumed session: manual-persist`; `/memory`
finds `BLUE-99`; `--continue` resumes the most recently updated session.
Snapshots are written under `$POLYMIND_ARTIFACT_DIR/sessions/`.

`--no-persist` prevents writes even with `--session`:

```bash
rm -f "$PM_QA/sessions/manual-nopersist.json"
polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 \
  --no-memory --session manual-nopersist --no-persist "Reply NOPERSIST-OK."
test ! -e "$PM_QA/sessions/manual-nopersist.json" && echo "not persisted"
```

### 11.3 Long-term recall ✅

```bash
# Save the sentinel and a preference in one run
polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 \
  "Remember the manual test sentinel is ORANGE-42. I prefer concise answers. Reply OK."

# New run: notes are injected automatically
polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 --no-mcp \
  "Using your long-term memory notes, what is the manual test sentinel? Reply with only the sentinel."
```

Expected: `ORANGE-42` (or the note you saved earlier).

With memory disabled, the same prompt must not see the note:

```bash
polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 --no-memory \
  "What is the manual test sentinel? If you do not know, reply exactly UNKNOWN."
```

Expected: `UNKNOWN`.

Inspect the store:

```bash
cat "$PM_QA/memory.json"
```

Explicit statements such as `remember ...`, `I prefer ...`, `always ...`,
`never ...`, and `my timezone is ...` are auto-captured. Duplicate notes are
deduplicated, and preferences/decisions are pinned during recall.

### 11.4 Compaction ✅

Compaction runs automatically before a model call when the estimated prompt
exceeds the threshold. To force and observe it, lower the thresholds in a
disposable config:

```bash
cat >> "$PM_QA/polymind.yaml" <<'YAML'
agent:
  memory:
    preserve_turns: 1
    min_compact_tokens: 1
YAML

cd /tmp/polymind-agent
printf 'Hello, the magic number is 7.\nWhat is 2+2?\n/compact\n/session\n/exit\n' | \
  polymind agent -m "$QA_MODEL" --tool-mode off --max-steps 1 --session compact-demo
```

Expected:

```text
Compacted (summarized): ... tokens, 0 observation(s) stubbed
Session: compact-demo
Turns: 1 · summary: ... chars · memory notes: ...
```

Verify restore:

```bash
printf '/session\n/exit\n' | \
  polymind agent -m "$QA_MODEL" --session compact-demo
```

Expected: `Resumed session: compact-demo (1 turn(s))` and a non-zero summary
size.

Compaction behavior:

1. Old tool observations are stubbed first (no model call).
2. Old turns outside `preserve_turns` are summarized with the model.
3. Rolling summaries extend the previous summary instead of re-reading all
   history.
4. Native tool-call/result pairs are never split.
5. The newest observation is always preserved.

`--no-memory` disables automatic compaction and long-term notes. `--session` and
`--continue` enable persistence for that run; add `--no-persist` to suppress
snapshot writes. One-shot runs without a session are not persisted.

---

## 12. TUI ▶

The TUI covers the CLI feature surface. It requires an interactive terminal.

```bash
# Python/Textual frontend (included in the base install)
pip install -U polymind-ai
polymind tui

# Rust/ratatui frontend
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh
polymind-tui
```

Verify navigation and layout:

| Key | Screen | Check |
|-----|--------|-------|
| `1` | Dashboard | status cards populate, quick actions switch screens |
| `2` | Models | Installed/Search/Maintenance tabs render tables |
| `3` | Hardware | profile lists CPU, memory, GPU, llama.cpp; validation log |
| `4` | Runtime | Profiles/Optimize/Chat tabs; selects offer installed models |
| `5` | Pipelines | Run/Status/Suggestions tabs render and refresh |
| `6` | Confidence | Scores/Domains/Compute tabs; detail modal opens |
| `7` | Library | Domains/Suites/Categories tables; CRUD forms open |
| `8` | Config | Overview/Get & Set/Logging/Pipeline tabs render |
| `9` | Skills | Tools/SKILL.md/MCP tables and status panel render |
| `0` | Agent | chat input, options form, clear action |
| `D` | Diagnostics | Doctor/Demo/Capability tabs render |
| `C` | Console | `doctor` command returns CLI output |
| `?` / `F1` | Help | command reference modal opens; `Esc` closes |
| `q` | — | quits cleanly |

Action checks:

1. Models → Search: enter a query and confirm the results table fills.
   Selecting a row and choosing Download opens the pre-filled form.
2. Models → Delete selected: confirm the modal, then verify the row disappears.
3. Hardware → Scan/Validate: confirm output appears in the validation log.
4. Runtime → Show/Validate/Optimize: verify detail modal and log/status output.
5. Pipelines → Configure roles + Run: role summary updates, results stream to
   the log.
6. Library: create a custom domain, then add a suite and question to it.
7. Config → Get & Set: read `runtime.<id>.gpu_layers`, then set logging values.
8. Skills: toggle a skill, inspect a SKILL.md package, and add/remove an MCP
   server.
9. Diagnostics → Doctor: at least one check result appears; demo seed creates
   the five demo domains.
10. Agent: send a prompt with a selected model and confirm tool/step metadata
    appears. When the model requests a sensitive tool (shell, Python, network)
    or a write outside the working directory, an approval modal shows the tool,
    permission, and arguments. Verify Allow once, Always allow, and Deny.
    In-workspace writes proceed without a prompt; read-only mode blocks them.
11. Console: run `doctor` and `model list`; output appears in the log.
12. Long operations (download, optimize, compute) should not freeze navigation.

### Rust/ratatui frontend (optional) ▶

The Rust frontend (`tui-rs/`) mirrors the Textual screens and uses the same
`CoreBackend` through the hidden `tui-api` bridge. Install the command without a
Rust toolchain, or build from a checkout.

```bash
# Install or upgrade the release binary
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh
polymind-tui

# Uninstall
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh -s -- uninstall

# Development from the repository root; discovery prefers `uv run polymind`
make tui-rs

# Checks and tests
make tui-rs-check
make tui-rs-test

# Explicit backend selection
POLYMIND_BIN="uv run polymind" cargo run --manifest-path tui-rs/Cargo.toml
```

Verify:

1. Chat/console scrolling: `C` → `i` → `model list`; output appears and
   `↑`/`↓` scrolls it.
2. Agent: `0` → `i` sends a prompt; `o` opens the 11-field options form and
   saves model/tool mode/max steps/read-only/network/MCP/memory/session/
   continue/verbose/working-directory values.
3. Approvals: trigger a shell or Python tool call from Agent. The modal shows
   the tool, permission, and JSON arguments; `y` allows once, `a` allows for the
   session, and `n` denies. In-workspace writes run without a modal; writes
   outside the working directory prompt.
4. Models: `2` → `s` searches Hugging Face; selecting a result and pressing
   `w` opens a pre-filled download form.
5. Library: `7` → `n` creates a domain; suites and question forms use the same
   backend methods as the Textual TUI.
6. Help: `?` lists every screen action; `Esc` closes it.
7. Quit: `q` exits promptly, including while a long action is running; the
   backend child process is terminated.
8. Discovery: an installed `polymind` without `tui-api` is rejected, and the
   launcher falls back to `uv run polymind` in a source checkout.

---

## 13. Automated verification

Run the full suite before and after manual testing:

```bash
cd /polymind/polymind
uv run pytest tests/ -q
uv run ruff check src tests
uv run ruff format --check src tests
make check
```

Expected at the time of writing:

```text
412 passed
All checks passed!
```

---

## 14. Verified feature matrix

| Area | Status | Notes |
|------|--------|-------|
| CLI help and doctor | ✅ | all commands load |
| Model search/download/list/scan/delete | ✅ | downloaded and deleted a 1.13 MiB GGUF |
| Hardware scan/show/validate | ✅ | temp profile |
| Runtime show/validate | ✅ | existing optimized profiles |
| Runtime optimize | ▶ | expensive benchmark |
| Runtime plain chat | ▶ | interactive |
| Pipeline status/suggest/quick/run | ✅ | role overrides and JSON |
| Confidence domains/show | ✅ | existing scores |
| Confidence compute/reset | ▶ | destructive/inference-heavy |
| Domain/suite CRUD and export/import | ✅ | temp domain |
| Config show/get/set/logging/pipeline | ✅ | temp config |
| Skills list/show/status/agents | ✅ | 10 built-ins |
| Direct tool tests | ✅ | all 9 file/shell/Python tools |
| Web fetch | ✅ | agent with `--network` |
| Python and YAML tool skills | ✅ | installed via `skills install` |
| SKILL.md discovery and loader | ✅ | custom `qa-demo` package |
| MCP stdio/HTTP/SSE | ✅ | local fake servers |
| MCP tool through agent | ✅ | `mcp__fake__echo` |
| Agent prompt/native/auto/off | ✅ | prompt/native/off run; auto via `runtime run` |
| Approvals and denial | ✅ | denied write/shell/python |
| Read-only and sandbox paths | ✅ | writes and `/etc` denied |
| Max steps / JSON / verbose | ✅ | max-steps failure and JSON |
| Memory capture/recall/forget | ✅ | ORANGE-42 / BLUE-99 sentinels |
| Session save/resume/continue | ✅ | named session round-trip |
| `--no-persist` | ✅ | no snapshot written |
| Compaction and rolling summary | ✅ | `/compact` on a lowered threshold |
| TUI (Textual) | ▶ | interactive terminal required |
| TUI (Rust/ratatui) | ▶ | interactive terminal + Rust toolchain |
| Rust fmt/clippy/tests | ✅ | `make tui-rs-check`, `make tui-rs-test` |
| TUI JSON bridge tests | ✅ | envelopes, batches, errors, output capture |
| Release workflow | ▶ | runs after merge to `main` |

---

## 15. Cleanup

```bash
rm -rf /tmp/polymind-manual /tmp/polymind-agent /tmp/polymind-manual-files
rm -rf /tmp/polymind-yaml-skill
rm -f /tmp/qa_mcp_echo.py /tmp/hello_skill.py /tmp/manual-smoke.yaml
unset POLYMIND_ARTIFACT_DIR QA_MODEL QA_DIR
```

If you used the real `.polymind/` directory for any destructive command,
restore it from git or your backup before continuing development.
