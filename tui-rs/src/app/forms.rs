use serde_json::{json, Value};

use crate::modal::{Choice, Field, FormKind, FormModal, Modal};
use crate::types::{Call, Page};

use super::{refresh, App, Outcome, PendingJob};

const DIFFICULTIES: [&str; 4] = ["easy", "medium", "hard", "expert"];
const EVALUATIONS: [(&str, &str); 5] = [
    ("Hybrid", "hybrid"),
    ("Exact match", "exact_match"),
    ("Keyword match", "keyword_match"),
    ("Code execution", "code_execution"),
    ("LLM judge", "llm_judge"),
];
const WORKLOADS: [(&str, &str); 8] = [
    ("Default", "default"),
    ("Decomposer", "decomposer"),
    ("Generator", "generator"),
    ("Regenerator", "regenerator"),
    ("Judge", "judge"),
    ("Interactive", "interactive"),
    ("Long context", "long_context"),
    ("All workloads", "all"),
];

fn choices(options: &[(&str, &str)]) -> Vec<Choice> {
    options
        .iter()
        .map(|(label, value)| Choice::new(*label, *value))
        .collect()
}

fn text_choices(options: &[&str]) -> Vec<Choice> {
    options
        .iter()
        .map(|value| Choice::new(*value, *value))
        .collect()
}

impl App {
    pub fn open_form(&mut self, kind: FormKind) {
        let (title, fields) = self.build_form(kind.clone());
        self.modal = Some(Modal::Form(FormModal::new(title, kind, fields)));
    }

    fn build_form(&self, kind: FormKind) -> (String, Vec<Field>) {
        match kind {
            FormKind::ModelSearch => (
                "Search Hugging Face GGUF models".to_string(),
                vec![
                    Field::text_with_placeholder("query", "Search query", "", "qwen2.5 coder gguf"),
                    Field::text("limit", "Limit", "20"),
                    Field::text_with_placeholder("quantization", "Quantization", "", "Q4_K_M"),
                    Field::text_with_placeholder("max_size", "Maximum size", "", "4GiB"),
                    Field::text_with_placeholder(
                        "author",
                        "Author / organisation",
                        "",
                        "bartowski",
                    ),
                    Field::text_with_placeholder("min_size", "Minimum size", "", "500MiB"),
                    Field::choice(
                        "sort",
                        "Sort by",
                        text_choices(&[
                            "downloads",
                            "created_at",
                            "last_modified",
                            "likes",
                            "trending_score",
                        ]),
                        "downloads",
                    ),
                ],
            ),
            FormKind::ModelDownload => {
                let (repo_id, filename) = self
                    .selected_search()
                    .map(|item| (item.repo_id.clone(), item.filename.clone()))
                    .unwrap_or_default();
                (
                    "Download model".to_string(),
                    vec![
                        Field::text_with_placeholder(
                            "repo_id",
                            "Hugging Face repository",
                            repo_id,
                            "bartowski/Llama-3.2-3B-Instruct-GGUF",
                        ),
                        Field::text_with_placeholder(
                            "filename",
                            "GGUF filename",
                            filename,
                            "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
                        ),
                        Field::text("output", "Output directory (blank = model directory)", ""),
                    ],
                )
            }
            FormKind::ModelScanDirectory => (
                "Scan for GGUF models".to_string(),
                vec![Field::text_with_placeholder(
                    "directory",
                    "Directory to scan (blank = default locations)",
                    "",
                    "/path/to/models",
                )],
            ),
            FormKind::ModelMigrate => (
                "Migrate legacy models".to_string(),
                vec![Field::text_with_placeholder(
                    "source",
                    "Legacy source directory (blank = auto-detect)",
                    "",
                    "~/models",
                )],
            ),
            FormKind::RuntimeOptimize => {
                let mut models = self
                    .data
                    .runtime
                    .profiles
                    .iter()
                    .map(|row| {
                        Choice::new(
                            format!("{}: {}", row.model_id, row.filename),
                            row.model_id.clone(),
                        )
                    })
                    .collect::<Vec<_>>();
                if models.is_empty() {
                    models = refresh::model_choices(&self.models_cache);
                }
                (
                    "Optimize runtime".to_string(),
                    vec![
                        Field::choice("model_id", "Model", models, ""),
                        Field::boolean("all_models", "Optimize all models", false),
                        Field::choice("workload", "Workload", choices(&WORKLOADS), "default"),
                        Field::boolean("force", "Force re-benchmark", false),
                    ],
                )
            }
            FormKind::RuntimeChat => {
                let models = self
                    .data
                    .runtime
                    .profiles
                    .iter()
                    .map(|row| {
                        Choice::new(
                            format!("{}: {}", row.model_id, row.filename),
                            row.model_id.clone(),
                        )
                    })
                    .collect::<Vec<_>>();
                (
                    "Chat with a runtime model".to_string(),
                    vec![
                        Field::choice("model_id", "Model", models, ""),
                        Field::text_with_placeholder(
                            "prompt",
                            "Prompt",
                            "",
                            "Explain the selected code…",
                        ),
                    ],
                )
            }
            FormKind::PipelineRun => (
                "Run pipeline".to_string(),
                vec![
                    Field::text_with_placeholder(
                        "prompt",
                        "Pipeline prompt",
                        "",
                        "Describe the task for the pipeline…",
                    ),
                    Field::boolean("no_regenerate", "Skip regeneration", false),
                    Field::text_with_placeholder(
                        "decomposer",
                        "Decomposer model override (blank = auto)",
                        "",
                        "model-id",
                    ),
                    Field::text_with_placeholder(
                        "generator",
                        "Generator model override (blank = auto)",
                        "",
                        "model-id",
                    ),
                    Field::text_with_placeholder(
                        "regenerator",
                        "Regenerator model override (blank = auto)",
                        "",
                        "model-id",
                    ),
                    Field::text_with_placeholder(
                        "judge",
                        "Judge model override (blank = auto)",
                        "",
                        "model-id",
                    ),
                ],
            ),
            FormKind::PipelineQuick => (
                "Quick run".to_string(),
                vec![
                    Field::text_with_placeholder(
                        "prompt",
                        "Prompt",
                        "",
                        "Describe the task for one model…",
                    ),
                    Field::choice(
                        "model_id",
                        "Model (blank = auto)",
                        refresh::model_choices(&self.models_cache),
                        "",
                    ),
                ],
            ),
            FormKind::ConfidenceCompute => (
                "Compute confidence".to_string(),
                vec![
                    Field::choice(
                        "model_id",
                        "Model",
                        refresh::model_choices(&self.models_cache),
                        "",
                    ),
                    Field::choice(
                        "domain_id",
                        "Domain",
                        refresh::domain_choices(&self.domains_cache),
                        "",
                    ),
                    Field::boolean("force", "Force recomputation", false),
                ],
            ),
            FormKind::DomainCreate => (
                "Create domain".to_string(),
                vec![
                    Field::text_with_placeholder("id", "Domain ID", "", "my_domain"),
                    Field::text_with_placeholder("name", "Display name", "", "My Domain"),
                    Field::text("description", "Description", ""),
                ],
            ),
            FormKind::DomainEdit { id } => {
                let existing = self.domains_cache.iter().find(|domain| domain.id == id);
                (
                    format!("Edit domain · {id}"),
                    vec![
                        Field::text(
                            "name",
                            "Display name",
                            existing.map(|d| d.name.clone()).unwrap_or_default(),
                        ),
                        Field::text(
                            "description",
                            "Description",
                            existing.map(|d| d.description.clone()).unwrap_or_default(),
                        ),
                        Field::text(
                            "aliases",
                            "Aliases (comma-separated)",
                            existing.map(|d| d.aliases.clone()).unwrap_or_default(),
                        ),
                    ],
                )
            }
            FormKind::DomainExport { id } => (
                "Export domain".to_string(),
                vec![
                    Field::text("domain_id", "Domain ID", id),
                    Field::text("path", "Output path (blank = <id>.yaml)", ""),
                ],
            ),
            FormKind::DomainImport => (
                "Import domain".to_string(),
                vec![Field::text_with_placeholder(
                    "path",
                    "YAML file path",
                    "",
                    "domain.yaml",
                )],
            ),
            FormKind::SuiteCreate => {
                let domain_id = self
                    .selected_suite()
                    .map(|suite| suite.domain_id.clone())
                    .or_else(|| {
                        self.domains_cache
                            .iter()
                            .find(|domain| domain.kind != "builtin")
                            .or_else(|| self.domains_cache.first())
                            .map(|domain| domain.id.clone())
                    })
                    .unwrap_or_default();
                (
                    "Create suite".to_string(),
                    vec![
                        Field::text_with_placeholder(
                            "domain_id",
                            "Custom domain ID",
                            domain_id,
                            "my_domain",
                        ),
                        Field::text_with_placeholder("suite_id", "Suite ID", "", "core"),
                        Field::text_with_placeholder("name", "Suite name", "", "Core"),
                        Field::text("description", "Description", ""),
                        Field::choice(
                            "difficulty",
                            "Difficulty",
                            text_choices(&DIFFICULTIES),
                            "medium",
                        ),
                    ],
                )
            }
            FormKind::SuiteEdit {
                domain_id,
                suite_id,
            } => {
                let suite = self
                    .data
                    .library
                    .suites
                    .iter()
                    .find(|suite| suite.domain_id == domain_id && suite.suite_id == suite_id);
                (
                    format!("Edit suite · {suite_id}"),
                    vec![
                        Field::text(
                            "name",
                            "Suite name",
                            suite.map(|s| s.name.clone()).unwrap_or_default(),
                        ),
                        Field::text("description", "Description", ""),
                        Field::choice(
                            "difficulty",
                            "Difficulty",
                            text_choices(&DIFFICULTIES),
                            suite
                                .map(|s| s.difficulty.as_str())
                                .filter(|value| DIFFICULTIES.contains(value))
                                .unwrap_or("medium"),
                        ),
                    ],
                )
            }
            FormKind::QuestionAdd {
                domain_id,
                suite_id,
            } => (
                format!("Add question · {suite_id}"),
                vec![
                    Field::text_with_placeholder("question_id", "Question ID", "", "q1"),
                    Field::text("prompt", "Question prompt", ""),
                    Field::text("expected", "Expected answer", ""),
                    Field::choice("evaluation", "Evaluation", choices(&EVALUATIONS), "hybrid"),
                    Field::text_with_placeholder(
                        "keywords",
                        "Keywords (comma-separated)",
                        "",
                        "alpha,beta",
                    ),
                    Field::text("domain_id", "Domain ID", domain_id),
                    Field::text("suite_id", "Suite ID", suite_id),
                ],
            ),
            FormKind::QuestionEdit {
                domain_id,
                suite_id,
            } => (
                format!("Edit question · {suite_id}"),
                vec![
                    Field::text_with_placeholder("question_id", "Question ID", "", "q1"),
                    Field::text("prompt", "New prompt (blank = unchanged)", ""),
                    Field::text("expected", "New expected answer (blank = unchanged)", ""),
                    Field::choice("evaluation", "Evaluation", choices(&EVALUATIONS), "hybrid"),
                    Field::text("keywords", "Keywords (blank = unchanged)", ""),
                    Field::text("domain_id", "Domain ID", domain_id),
                    Field::text("suite_id", "Suite ID", suite_id),
                ],
            ),
            FormKind::QuestionRemove {
                domain_id,
                suite_id,
            } => (
                format!("Remove question · {suite_id}"),
                vec![
                    Field::text_with_placeholder("question_id", "Question ID", "", "q1"),
                    Field::text("domain_id", "Domain ID", domain_id),
                    Field::text("suite_id", "Suite ID", suite_id),
                ],
            ),
            FormKind::CategoryCreate => (
                "Add category".to_string(),
                vec![
                    Field::text_with_placeholder("id", "Category ID", "", "frontend"),
                    Field::text_with_placeholder("name", "Display name", "", "Frontend"),
                    Field::text("description", "Description", ""),
                    Field::text("aliases", "Aliases (comma-separated)", ""),
                ],
            ),
            FormKind::CategoryClone { id } => (
                "Clone category".to_string(),
                vec![
                    Field::text("category_id", "Source category", id),
                    Field::text_with_placeholder("new_id", "New category ID", "", "frontend_v2"),
                ],
            ),
            FormKind::ConfigGet => (
                "Read configuration key".to_string(),
                vec![Field::text_with_placeholder(
                    "key",
                    "Key",
                    "",
                    "runtime.1.gpu_layers or POLYMIND_MODEL_DIR",
                )],
            ),
            FormKind::ConfigSet => (
                "Set configuration value".to_string(),
                vec![
                    Field::text_with_placeholder("key", "Key", "", "pipeline.max_concurrent"),
                    Field::text_with_placeholder("value", "Value", "", "2"),
                ],
            ),
            FormKind::LoggingSet => (
                "Set logging value".to_string(),
                vec![
                    Field::choice(
                        "key",
                        "Setting",
                        text_choices(&[
                            "enabled",
                            "max_bytes",
                            "backup_count",
                            "max_age_days",
                            "max_total_files",
                            "max_total_size_mb",
                        ]),
                        "enabled",
                    ),
                    Field::text("value", "New value", ""),
                ],
            ),
            FormKind::PipelineSet => (
                "Set pipeline value".to_string(),
                vec![
                    Field::choice(
                        "key",
                        "Setting",
                        text_choices(&[
                            "max_concurrent",
                            "timeout_seconds",
                            "max_retries",
                            "min_task_score",
                        ]),
                        "max_concurrent",
                    ),
                    Field::text("value", "New value", ""),
                ],
            ),
            FormKind::SkillTest => {
                let name = self
                    .selected_skill()
                    .or_else(|| self.selected_agent_skill())
                    .map(|skill| skill.name.clone())
                    .unwrap_or_default();
                (
                    "Test skill".to_string(),
                    vec![
                        Field::text("name", "Skill name", name),
                        Field::text_with_placeholder(
                            "arguments",
                            "Arguments (JSON object)",
                            "{}",
                            "{\"path\": \"/tmp\"}",
                        ),
                    ],
                )
            }
            FormKind::SkillInstall => (
                "Install skill".to_string(),
                vec![Field::text_with_placeholder(
                    "path",
                    "File or directory",
                    "",
                    "~/my-skill",
                )],
            ),
            FormKind::McpAdd => (
                "Add MCP server".to_string(),
                vec![
                    Field::text_with_placeholder("name", "Server name", "", "filesystem"),
                    Field::text_with_placeholder("command", "Command (stdio)", "", "npx"),
                    Field::text_with_placeholder(
                        "args",
                        "Arguments (shell syntax)",
                        "",
                        "-y @modelcontextprotocol/server-filesystem /tmp",
                    ),
                    Field::text("url", "URL (HTTP/SSE)", ""),
                    Field::text("env", "Environment (JSON object)", "{}"),
                    Field::text("headers", "Headers (JSON object)", "{}"),
                    Field::choice(
                        "transport",
                        "Transport",
                        text_choices(&["stdio", "http", "sse"]),
                        "stdio",
                    ),
                    Field::text("timeout", "Timeout (seconds)", "30"),
                    Field::boolean("requires_approval", "Requires approval", false),
                ],
            ),
            FormKind::AgentAsk => (
                "Ask the agent".to_string(),
                vec![Field::text_with_placeholder(
                    "prompt",
                    "Prompt",
                    "",
                    "Ask the agent…",
                )],
            ),
            FormKind::AgentOptions => {
                let options = &self.data.agent.options;
                (
                    "Agent options".to_string(),
                    vec![
                        Field::choice(
                            "model_id",
                            "Model",
                            refresh::model_choices(&self.models_cache),
                            &options.model_id,
                        ),
                        Field::choice(
                            "tool_mode",
                            "Tool mode",
                            text_choices(&["auto", "native", "prompt", "off"]),
                            &options.tool_mode,
                        ),
                        Field::text(
                            "max_steps",
                            "Max steps (0 = config default)",
                            options.max_steps.to_string(),
                        ),
                        Field::boolean("read_only", "Read-only tools", options.read_only),
                        Field::choice(
                            "network",
                            "Network access",
                            choices(&[("Inherit config", "inherit"), ("On", "on"), ("Off", "off")]),
                            &options.network,
                        ),
                        Field::boolean("no_mcp", "Disable MCP servers", options.no_mcp),
                        Field::boolean("memory", "Memory and compaction", options.memory),
                        Field::text(
                            "session",
                            "Session name (blank = not persisted)",
                            &options.session,
                        ),
                        Field::boolean(
                            "continue_session",
                            "Continue latest session",
                            options.continue_session,
                        ),
                        Field::boolean("verbose", "Verbose tool output", options.verbose),
                        Field::text(
                            "working_dir",
                            "Working directory (blank = current)",
                            &options.working_dir,
                        ),
                    ],
                )
            }
            FormKind::ConsoleCommand => (
                "Run Polymind command".to_string(),
                vec![Field::text_with_placeholder(
                    "command",
                    "Command (without the `polymind` prefix)",
                    "",
                    "model list",
                )],
            ),
        }
    }

    pub fn submit_form(&mut self, form: &FormModal) -> Result<(), String> {
        match form.kind.clone() {
            FormKind::ModelSearch => {
                form.require(&["query"])?;
                let calls = vec![Call::new(
                    "search_models",
                    json!({
                        "query": form.text("query"),
                        "limit": form.integer("limit").unwrap_or(20),
                        "quantization": form.text("quantization"),
                        "max_size": form.text("max_size"),
                        "author": form.text("author"),
                        "min_size": form.text("min_size"),
                        "sort": form.choice("sort"),
                    }),
                )];
                self.dispatch(
                    calls,
                    PendingJob::Action {
                        page: Page::Models,
                        outcome: Outcome::ModelSearch,
                        label: "Search models".to_string(),
                    },
                    "Searching Hugging Face…",
                );
            }
            FormKind::ModelDownload => {
                form.require(&["repo_id", "filename"])?;
                self.log_action(
                    Page::Models,
                    "Download model",
                    "download_model",
                    json!({
                        "repo_id": form.text("repo_id"),
                        "filename": form.text("filename"),
                        "output": form.text("output"),
                    }),
                    true,
                );
            }
            FormKind::ModelScanDirectory => self.log_action(
                Page::Models,
                "Scan directory",
                "scan_models",
                json!({ "directory": form.text("directory"), "scan_all": false }),
                true,
            ),
            FormKind::ModelMigrate => self.log_action(
                Page::Models,
                "Migrate models",
                "migrate_models",
                json!({ "source": form.text("source") }),
                true,
            ),
            FormKind::RuntimeOptimize => {
                self.data.runtime.tab = 1;
                let all_models = form.boolean("all_models");
                let model_id = form.choice("model_id");
                if !all_models && model_id.is_empty() {
                    return Err("Select a model or enable 'Optimize all models'.".to_string());
                }
                self.log_action(
                    Page::Runtime,
                    if all_models {
                        "Optimize all runtimes"
                    } else {
                        "Optimize runtime"
                    },
                    "optimize_runtime",
                    json!({
                        "model_id": if all_models { String::new() } else { model_id },
                        "all_models": all_models,
                        "workload": form.choice("workload"),
                        "force": form.boolean("force"),
                    }),
                    true,
                );
            }
            FormKind::RuntimeChat => {
                form.require(&["model_id", "prompt"])?;
                let model_id = form.choice("model_id");
                let prompt = form.text("prompt");
                self.data.runtime.chat.push(crate::state::TranscriptEntry {
                    role: "user",
                    content: prompt.clone(),
                });
                self.dispatch(
                    vec![Call::new(
                        "chat",
                        json!({ "model_id": model_id, "prompt": prompt }),
                    )],
                    PendingJob::Action {
                        page: Page::Runtime,
                        outcome: Outcome::RuntimeChat,
                        label: "Chat".to_string(),
                    },
                    "Waiting for the model…",
                );
            }
            FormKind::PipelineRun => {
                form.require(&["prompt"])?;
                self.data.pipelines.tab = 0;
                let roles = refresh::roles_json(&[
                    ("decomposer", form.text("decomposer")),
                    ("generator", form.text("generator")),
                    ("regenerator", form.text("regenerator")),
                    ("judge", form.text("judge")),
                ]);
                self.log_action(
                    Page::Pipelines,
                    "Pipeline run",
                    "run_pipeline",
                    json!({
                        "prompt": form.text("prompt"),
                        "roles": roles,
                        "no_regenerate": form.boolean("no_regenerate"),
                    }),
                    false,
                );
            }
            FormKind::PipelineQuick => {
                form.require(&["prompt"])?;
                self.data.pipelines.tab = 0;
                self.log_action(
                    Page::Pipelines,
                    "Quick run",
                    "run_quick",
                    json!({
                        "prompt": form.text("prompt"),
                        "model_id": form.choice("model_id"),
                    }),
                    false,
                );
            }
            FormKind::ConfidenceCompute => {
                self.data.confidence.tab = 2;
                self.log_action(
                    Page::Confidence,
                    "Compute confidence",
                    "compute_confidence",
                    json!({
                        "model_id": form.choice("model_id"),
                        "domain_id": form.choice("domain_id"),
                        "force": form.boolean("force"),
                    }),
                    true,
                );
            }
            FormKind::DomainCreate => {
                form.require(&["id", "name"])?;
                self.log_action(
                    Page::Library,
                    "Create domain",
                    "create_domain",
                    json!({
                        "domain_id": form.text("id"),
                        "name": form.text("name"),
                        "description": form.text("description"),
                    }),
                    true,
                );
            }
            FormKind::DomainEdit { id } => self.log_action(
                Page::Library,
                "Update domain",
                "update_domain",
                json!({
                    "domain_id": id,
                    "name": form.text("name"),
                    "description": form.text("description"),
                    "aliases": form.text("aliases"),
                }),
                true,
            ),
            FormKind::DomainExport { .. } => {
                form.require(&["domain_id"])?;
                self.log_action(
                    Page::Library,
                    "Export domain",
                    "export_domain",
                    json!({
                        "domain_id": form.text("domain_id"),
                        "path": form.text("path"),
                    }),
                    false,
                );
            }
            FormKind::DomainImport => {
                form.require(&["path"])?;
                self.log_action(
                    Page::Library,
                    "Import domain",
                    "import_domain",
                    json!({ "path": form.text("path") }),
                    true,
                );
            }
            FormKind::SuiteCreate => {
                form.require(&["domain_id", "suite_id", "name"])?;
                self.log_action(
                    Page::Library,
                    "Create suite",
                    "create_suite",
                    json!({
                        "domain_id": form.text("domain_id"),
                        "suite_id": form.text("suite_id"),
                        "name": form.text("name"),
                        "description": form.text("description"),
                        "difficulty": form.choice("difficulty"),
                    }),
                    true,
                );
            }
            FormKind::SuiteEdit {
                domain_id,
                suite_id,
            } => self.log_action(
                Page::Library,
                "Update suite",
                "update_suite",
                json!({
                    "domain_id": domain_id,
                    "suite_id": suite_id,
                    "name": form.text("name"),
                    "description": form.text("description"),
                    "difficulty": form.choice("difficulty"),
                }),
                true,
            ),
            FormKind::QuestionAdd {
                domain_id,
                suite_id,
            } => {
                form.require(&["question_id", "prompt", "expected"])?;
                self.log_action(
                    Page::Library,
                    "Add question",
                    "add_question",
                    json!({
                        "domain_id": domain_id,
                        "suite_id": suite_id,
                        "question_id": form.text("question_id"),
                        "prompt": form.text("prompt"),
                        "expected": form.text("expected"),
                        "evaluation": form.choice("evaluation"),
                        "keywords": form.text("keywords"),
                    }),
                    true,
                );
            }
            FormKind::QuestionEdit {
                domain_id,
                suite_id,
            } => {
                form.require(&["question_id"])?;
                self.log_action(
                    Page::Library,
                    "Update question",
                    "update_question",
                    json!({
                        "domain_id": domain_id,
                        "suite_id": suite_id,
                        "question_id": form.text("question_id"),
                        "prompt": form.text("prompt"),
                        "expected": form.text("expected"),
                        "evaluation": form.choice("evaluation"),
                        "keywords": form.text("keywords"),
                    }),
                    true,
                );
            }
            FormKind::QuestionRemove {
                domain_id,
                suite_id,
            } => {
                form.require(&["question_id"])?;
                self.modal = Some(Modal::Confirm(crate::modal::ConfirmModal::new(
                    "Remove question",
                    format!(
                        "Remove question {} from {}/{}?",
                        form.text("question_id"),
                        domain_id,
                        suite_id
                    ),
                    crate::modal::ConfirmAction::RemoveQuestion {
                        domain_id,
                        suite_id,
                        question_id: form.text("question_id"),
                    },
                    true,
                )));
            }
            FormKind::CategoryCreate => {
                form.require(&["id", "name"])?;
                self.log_action(
                    Page::Library,
                    "Create category",
                    "create_category",
                    json!({
                        "category_id": form.text("id"),
                        "name": form.text("name"),
                        "description": form.text("description"),
                        "aliases": form.text("aliases"),
                    }),
                    true,
                );
            }
            FormKind::CategoryClone { .. } => {
                form.require(&["category_id", "new_id"])?;
                self.log_action(
                    Page::Library,
                    "Clone category",
                    "clone_category",
                    json!({
                        "category_id": form.text("category_id"),
                        "new_id": form.text("new_id"),
                    }),
                    true,
                );
            }
            FormKind::ConfigGet => {
                form.require(&["key"])?;
                let key = form.text("key");
                self.dispatch(
                    vec![Call::new("config_get", json!({ "key": key }))],
                    PendingJob::Action {
                        page: Page::Config,
                        outcome: Outcome::ConfigGet,
                        label: format!("Config · {key}"),
                    },
                    "Reading configuration…",
                );
            }
            FormKind::ConfigSet => {
                form.require(&["key", "value"])?;
                self.log_action(
                    Page::Config,
                    "Set configuration",
                    "config_set",
                    json!({ "key": form.text("key"), "value": form.text("value") }),
                    true,
                );
            }
            FormKind::LoggingSet => {
                form.require(&["value"])?;
                self.log_action(
                    Page::Config,
                    "Set logging value",
                    "logging_set",
                    json!({ "key": form.choice("key"), "value": form.text("value") }),
                    true,
                );
            }
            FormKind::PipelineSet => {
                form.require(&["value"])?;
                self.log_action(
                    Page::Config,
                    "Set pipeline value",
                    "pipeline_set",
                    json!({ "key": form.choice("key"), "value": form.text("value") }),
                    true,
                );
            }
            FormKind::SkillTest => {
                form.require(&["name", "arguments"])?;
                let arguments: Value = serde_json::from_str(&form.text("arguments"))
                    .map_err(|error| format!("Arguments must be valid JSON: {error}"))?;
                if !arguments.is_object() {
                    return Err("Arguments must be a JSON object.".to_string());
                }
                self.detail_action(
                    Page::Skills,
                    "Skill test",
                    "test_skill",
                    json!({ "name": form.text("name"), "arguments": arguments.to_string() }),
                );
            }
            FormKind::SkillInstall => {
                form.require(&["path"])?;
                self.log_action(
                    Page::Skills,
                    "Install skill",
                    "install_skill",
                    json!({ "path": form.text("path") }),
                    true,
                );
            }
            FormKind::McpAdd => {
                form.require(&["name"])?;
                let env: Value = serde_json::from_str(&form.text("env"))
                    .map_err(|error| format!("Environment must be valid JSON: {error}"))?;
                let headers: Value = serde_json::from_str(&form.text("headers"))
                    .map_err(|error| format!("Headers must be valid JSON: {error}"))?;
                if !env.is_object() || !headers.is_object() {
                    return Err("Environment and headers must be JSON objects.".to_string());
                }
                self.log_action(
                    Page::Skills,
                    "Add MCP server",
                    "mcp_add",
                    json!({
                        "name": form.text("name"),
                        "command": form.text("command"),
                        "url": form.text("url"),
                        "transport": form.choice("transport"),
                        "args": form.text("args"),
                        "timeout": form.integer("timeout").unwrap_or(30),
                        "requires_approval": form.boolean("requires_approval"),
                        "env": env.to_string(),
                        "headers": headers.to_string(),
                    }),
                    true,
                );
            }
            FormKind::AgentAsk => {
                form.require(&["prompt"])?;
                let prompt = form.text("prompt");
                self.data
                    .agent
                    .transcript
                    .push(crate::state::TranscriptEntry {
                        role: "user",
                        content: prompt.clone(),
                    });
                self.data.agent.scroll = 0;
                let options = self.data.agent.options.to_json();
                self.dispatch(
                    vec![Call::new(
                        "agent_ask",
                        json!({ "prompt": prompt, "options": options }),
                    )],
                    PendingJob::Action {
                        page: Page::Agent,
                        outcome: Outcome::Agent,
                        label: "Agent turn".to_string(),
                    },
                    "Agent is thinking…",
                );
            }
            FormKind::AgentOptions => {
                let mut options = self.data.agent.options.clone();
                options.model_id = form.choice("model_id");
                options.tool_mode = form.choice("tool_mode");
                options.max_steps = form.integer("max_steps").unwrap_or(0).max(0) as u64;
                options.read_only = form.boolean("read_only");
                options.network = form.choice("network");
                options.no_mcp = form.boolean("no_mcp");
                options.memory = form.boolean("memory");
                options.session = form.text("session").trim().to_string();
                options.continue_session = form.boolean("continue_session");
                options.verbose = form.boolean("verbose");
                options.working_dir = form.text("working_dir").trim().to_string();
                self.data.agent.options = options;
                self.set_status("Agent options updated", super::StatusKind::Success);
            }
            FormKind::ConsoleCommand => {
                form.require(&["command"])?;
                let raw = form.text("command").trim().to_string();
                let command = raw
                    .strip_prefix("polymind ")
                    .unwrap_or(&raw)
                    .trim()
                    .to_string();
                if command.is_empty() {
                    return Err("Enter a command.".to_string());
                }
                self.dispatch(
                    vec![Call::new("run_command", json!({ "command": command }))],
                    PendingJob::Action {
                        page: Page::Console,
                        outcome: Outcome::Console,
                        label: command,
                    },
                    "Running command…",
                );
            }
        }
        Ok(())
    }
}
