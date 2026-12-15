use serde_json::json;

use crate::modal::{ConfirmAction, ConfirmModal, DetailModal, FormKind, Modal};
use crate::types::{Call, Page};

use super::{App, Outcome, PendingJob};

impl App {
    pub fn handle_action_key(&mut self, ch: char) {
        match self.page {
            Page::Dashboard => {}
            Page::Models => self.models_key(ch),
            Page::Hardware => self.hardware_key(ch),
            Page::Runtime => self.runtime_key(ch),
            Page::Pipelines => self.pipelines_key(ch),
            Page::Confidence => self.confidence_key(ch),
            Page::Library => self.library_key(ch),
            Page::Config => self.config_key(ch),
            Page::Skills => self.skills_key(ch),
            Page::Agent => self.agent_key(ch),
            Page::Diagnostics => self.diagnostics_key(ch),
            Page::Console => {
                if ch == 'i' || ch == '/' {
                    self.open_form(FormKind::ConsoleCommand);
                }
            }
        }
    }

    pub fn handle_enter(&mut self) {
        match self.page {
            Page::Dashboard | Page::Hardware | Page::Pipelines | Page::Config => {}
            Page::Models => {
                if self.data.models.tab == 1 {
                    self.open_form(FormKind::ModelDownload);
                } else if let Some(model) = self.selected_model() {
                    let text = format!(
                        "ID: {}\nRepository: {}\nFilename: {}\nSize: {}\nQuantization: {}\nStatus: {}\nPath: {}",
                        model.id, model.repo_id, model.filename, model.size, model.quantization,
                        model.status, model.path
                    );
                    self.modal = Some(Modal::Detail(DetailModal::new(
                        format!("Model · {}", model.id),
                        text,
                    )));
                }
            }
            Page::Runtime => {
                if let Some(model_id) = self.selected_profile().map(|row| row.model_id.clone()) {
                    self.detail(
                        format!("Runtime profile · {model_id}"),
                        vec![Call::new("runtime_detail", json!({ "model_id": model_id }))],
                    );
                }
            }
            Page::Confidence => {
                if self.data.confidence.tab == 1 {
                    if let Some(domain) = self.selected_domain() {
                        let domain_id = domain.id.clone();
                        self.detail(
                            format!("Domain · {domain_id}"),
                            vec![Call::new(
                                "domain_detail",
                                json!({ "domain_id": domain_id }),
                            )],
                        );
                    }
                } else if let Some(row) = self.selected_confidence() {
                    let model_id = row.model_id.clone();
                    let domain = row.domain.clone();
                    self.detail(
                        format!("Confidence · {model_id} · {domain}"),
                        vec![Call::new(
                            "confidence_detail",
                            json!({ "model_id": model_id, "domain_id": domain }),
                        )],
                    );
                }
            }
            Page::Library => self.library_enter(),
            Page::Skills => self.skills_enter(),
            Page::Agent | Page::Console => self.open_form(FormKind::AgentAsk),
            Page::Diagnostics => self.diagnostics_enter(),
        }
    }

    pub fn switch_tab(&mut self, delta: i32) {
        let len = self.page.tabs().len();
        if len == 0 {
            return;
        }
        let current = self.current_tab() as i32;
        let next = (current + delta).rem_euclid(len as i32) as usize;
        self.set_current_tab(next);
    }

    pub fn current_tab(&self) -> usize {
        match self.page {
            Page::Models => self.data.models.tab,
            Page::Hardware => self.data.hardware.tab,
            Page::Runtime => self.data.runtime.tab,
            Page::Pipelines => self.data.pipelines.tab,
            Page::Confidence => self.data.confidence.tab,
            Page::Library => self.data.library.tab,
            Page::Config => self.data.config.tab,
            Page::Skills => self.data.skills.tab,
            Page::Agent => self.data.agent.tab,
            Page::Diagnostics => self.data.diagnostics.tab,
            Page::Dashboard | Page::Console => 0,
        }
    }

    pub fn set_current_tab(&mut self, tab: usize) {
        match self.page {
            Page::Models => self.data.models.tab = tab,
            Page::Hardware => {
                self.data.hardware.tab = tab;
                self.data.hardware.scroll = 0;
            }
            Page::Runtime => {
                self.data.runtime.tab = tab;
                self.data.runtime.chat_scroll = 0;
            }
            Page::Pipelines => {
                self.data.pipelines.tab = tab;
                self.data.pipelines.scroll = 0;
            }
            Page::Confidence => self.data.confidence.tab = tab,
            Page::Library => self.data.library.tab = tab,
            Page::Config => {
                self.data.config.tab = tab;
                self.data.config.scroll = 0;
            }
            Page::Skills => self.data.skills.tab = tab,
            Page::Agent => {
                self.data.agent.tab = tab;
                self.data.agent.info_scroll = 0;
            }
            Page::Diagnostics => self.data.diagnostics.tab = tab,
            Page::Dashboard | Page::Console => {}
        }
    }

    // ── Models ──────────────────────────────────────────────

    fn models_key(&mut self, ch: char) {
        match ch {
            's' => self.open_form(FormKind::ModelSearch),
            'w' => self.open_form(FormKind::ModelDownload),
            'a' => self.log_action(
                Page::Models,
                "Scan models",
                "scan_models",
                json!({ "scan_all": false }),
                true,
            ),
            'A' => self.open_form(FormKind::ModelScanDirectory),
            'l' => self.log_action(
                Page::Models,
                "Scan all locations",
                "scan_models",
                json!({ "scan_all": true }),
                true,
            ),
            'm' => self.open_form(FormKind::ModelMigrate),
            'x' => {
                if let Some(model) = self.selected_model().cloned() {
                    self.modal = Some(Modal::Confirm(ConfirmModal::new(
                        "Delete model",
                        format!(
                            "Delete model {} and its file from disk?\n{}",
                            model.id, model.path
                        ),
                        ConfirmAction::DeleteModel(model.id),
                        true,
                    )));
                } else {
                    self.fail("Select an installed model first.");
                }
            }
            _ => {}
        }
    }

    // ── Hardware ────────────────────────────────────────────

    fn hardware_key(&mut self, ch: char) {
        match ch {
            'f' => {
                self.data.hardware.tab = 1;
                self.log_action(
                    Page::Hardware,
                    "Scan hardware",
                    "scan_hardware",
                    json!({}),
                    true,
                );
            }
            'v' => {
                self.data.hardware.tab = 1;
                self.log_action(
                    Page::Hardware,
                    "Validate hardware",
                    "validate_hardware",
                    json!({}),
                    true,
                );
            }
            _ => {}
        }
    }

    // ── Runtime ─────────────────────────────────────────────

    fn runtime_key(&mut self, ch: char) {
        match ch {
            'o' => self.open_form(FormKind::RuntimeOptimize),
            'v' => {
                if let Some(model_id) = self.selected_profile().map(|row| row.model_id.clone()) {
                    self.log_action(
                        Page::Runtime,
                        "Validate runtime",
                        "validate_runtime",
                        json!({ "model_id": model_id }),
                        false,
                    );
                } else {
                    self.fail("Select a runtime profile first.");
                }
            }
            'i' => self.open_form(FormKind::RuntimeChat),
            _ => {}
        }
    }

    // ── Pipelines ───────────────────────────────────────────

    fn pipelines_key(&mut self, ch: char) {
        match ch {
            'u' => self.open_form(FormKind::PipelineRun),
            'k' => self.open_form(FormKind::PipelineQuick),
            'g' => {
                self.data.pipelines.tab = 2;
                self.refresh(Page::Pipelines);
            }
            _ => {}
        }
    }

    // ── Confidence ──────────────────────────────────────────

    fn confidence_key(&mut self, ch: char) {
        match ch {
            'c' => self.open_form(FormKind::ConfidenceCompute),
            'x' => {
                let model_id = self
                    .selected_confidence()
                    .map(|row| row.model_id.clone())
                    .unwrap_or_default();
                let scope = if model_id.is_empty() {
                    "all models".to_string()
                } else {
                    format!("model {model_id}")
                };
                self.modal = Some(Modal::Confirm(ConfirmModal::new(
                    "Reset confidence scores",
                    format!("Delete confidence scores for {scope}?"),
                    ConfirmAction::ResetConfidence(model_id),
                    true,
                )));
            }
            'd' => {
                if let Some(domain) = self.selected_confidence_domain().cloned() {
                    self.detail(
                        format!("Domain · {}", domain.id),
                        vec![Call::new(
                            "domain_detail",
                            json!({ "domain_id": domain.id }),
                        )],
                    );
                }
            }
            _ => {}
        }
    }

    // ── Library ─────────────────────────────────────────────

    fn library_key(&mut self, ch: char) {
        match self.data.library.tab {
            0 | 2 => match ch {
                'n' => {
                    if self.data.library.tab == 2 {
                        self.open_form(FormKind::CategoryCreate)
                    } else {
                        self.open_form(FormKind::DomainCreate)
                    }
                }
                'e' => {
                    if let Some(domain) = self.selected_domain().cloned() {
                        self.open_form(FormKind::DomainEdit { id: domain.id });
                    } else {
                        self.fail("Select a domain first.");
                    }
                }
                'x' => {
                    if let Some(domain) = self.selected_domain().cloned() {
                        let message = format!(
                            "Delete {} {} and all of its suites and questions?",
                            domain.kind, domain.id
                        );
                        self.modal = Some(Modal::Confirm(ConfirmModal::new(
                            "Delete domain",
                            message,
                            ConfirmAction::DeleteDomain(domain.id),
                            true,
                        )));
                    } else {
                        self.fail("Select a domain first.");
                    }
                }
                'c' if self.data.library.tab == 2 => {
                    if let Some(domain) = self.selected_domain().cloned() {
                        self.open_form(FormKind::CategoryClone { id: domain.id });
                    } else {
                        self.fail("Select a category first.");
                    }
                }
                'o' => self.open_form(FormKind::DomainExport {
                    id: self
                        .selected_domain()
                        .map(|domain| domain.id.clone())
                        .unwrap_or_default(),
                }),
                'i' => self.open_form(FormKind::DomainImport),
                _ => {}
            },
            1 => match ch {
                'n' => self.open_form(FormKind::SuiteCreate),
                'e' => {
                    if let Some(suite) = self.selected_suite().cloned() {
                        self.open_form(FormKind::SuiteEdit {
                            domain_id: suite.domain_id,
                            suite_id: suite.suite_id,
                        });
                    } else {
                        self.fail("Select a suite first.");
                    }
                }
                'x' => {
                    if let Some(suite) = self.selected_suite().cloned() {
                        self.modal = Some(Modal::Confirm(ConfirmModal::new(
                            "Delete suite",
                            format!(
                                "Delete suite {} / {} and its questions?",
                                suite.domain_id, suite.suite_id
                            ),
                            ConfirmAction::DeleteSuite {
                                domain_id: suite.domain_id,
                                suite_id: suite.suite_id,
                            },
                            true,
                        )));
                    } else {
                        self.fail("Select a suite first.");
                    }
                }
                'a' => {
                    if let Some(suite) = self.selected_suite().cloned() {
                        self.open_form(FormKind::QuestionAdd {
                            domain_id: suite.domain_id,
                            suite_id: suite.suite_id,
                        });
                    } else {
                        self.fail("Select a suite first.");
                    }
                }
                'u' => {
                    if let Some(suite) = self.selected_suite().cloned() {
                        self.open_form(FormKind::QuestionEdit {
                            domain_id: suite.domain_id,
                            suite_id: suite.suite_id,
                        });
                    } else {
                        self.fail("Select a suite first.");
                    }
                }
                't' => {
                    if let Some(suite) = self.selected_suite().cloned() {
                        self.open_form(FormKind::QuestionRemove {
                            domain_id: suite.domain_id,
                            suite_id: suite.suite_id,
                        });
                    } else {
                        self.fail("Select a suite first.");
                    }
                }
                _ => {}
            },
            _ => {}
        }
    }

    fn library_enter(&mut self) {
        match self.data.library.tab {
            0 | 2 => {
                if let Some(domain) = self.selected_domain().cloned() {
                    self.detail(
                        format!("Domain · {}", domain.id),
                        vec![Call::new(
                            "domain_detail",
                            json!({ "domain_id": domain.id }),
                        )],
                    );
                }
            }
            1 => {
                if let Some(suite) = self.selected_suite().cloned() {
                    self.detail(
                        format!("Suite · {}", suite.suite_id),
                        vec![Call::new(
                            "suite_detail",
                            json!({ "domain_id": suite.domain_id, "suite_id": suite.suite_id }),
                        )],
                    );
                }
            }
            _ => {}
        }
    }

    // ── Config ──────────────────────────────────────────────

    fn config_key(&mut self, ch: char) {
        match ch {
            'g' => self.open_form(FormKind::ConfigGet),
            's' => self.open_form(FormKind::ConfigSet),
            'l' => self.open_form(FormKind::LoggingSet),
            'p' => self.open_form(FormKind::PipelineSet),
            _ => {}
        }
    }

    // ── Skills ──────────────────────────────────────────────

    fn skills_key(&mut self, ch: char) {
        match self.data.skills.tab {
            0 => match ch {
                't' => self.open_form(FormKind::SkillTest),
                'i' => self.open_form(FormKind::SkillInstall),
                ' ' => {
                    if let Some(skill) = self.selected_skill().cloned() {
                        let enabled = skill.status != "enabled";
                        self.log_action(
                            Page::Skills,
                            if enabled {
                                "Enable skill"
                            } else {
                                "Disable skill"
                            },
                            "toggle_skill",
                            json!({ "name": skill.name, "enabled": enabled }),
                            true,
                        );
                    } else {
                        self.fail("Select a skill first.");
                    }
                }
                _ => {}
            },
            1 => match ch {
                't' => self.open_form(FormKind::SkillTest),
                'i' => self.open_form(FormKind::SkillInstall),
                _ => {}
            },
            2 => match ch {
                'n' => self.open_form(FormKind::McpAdd),
                't' => {
                    if let Some(server) = self.selected_mcp().cloned() {
                        self.detail(
                            format!("MCP tools · {}", server.name),
                            vec![Call::new("mcp_tools", json!({ "name": server.name }))],
                        );
                    } else {
                        self.fail("Select an MCP server first.");
                    }
                }
                ' ' => {
                    if let Some(server) = self.selected_mcp().cloned() {
                        let enabled = server.status != "enabled";
                        self.log_action(
                            Page::Skills,
                            if enabled {
                                "Enable MCP server"
                            } else {
                                "Disable MCP server"
                            },
                            "mcp_toggle",
                            json!({ "name": server.name, "enabled": enabled }),
                            true,
                        );
                    } else {
                        self.fail("Select an MCP server first.");
                    }
                }
                'x' => {
                    if let Some(server) = self.selected_mcp().cloned() {
                        self.modal = Some(Modal::Confirm(ConfirmModal::new(
                            "Remove MCP server",
                            format!("Remove MCP server {} from polymind.yaml?", server.name),
                            ConfirmAction::RemoveMcp(server.name),
                            true,
                        )));
                    } else {
                        self.fail("Select an MCP server first.");
                    }
                }
                _ => {}
            },
            _ => {}
        }
    }

    fn skills_enter(&mut self) {
        let name = match self.data.skills.tab {
            2 => self.selected_mcp().map(|server| server.name.clone()),
            _ => self.selected_skill().map(|skill| skill.name.clone()),
        };
        if let Some(name) = name {
            if self.data.skills.tab == 2 {
                self.detail(
                    format!("MCP tools · {name}"),
                    vec![Call::new("mcp_tools", json!({ "name": name }))],
                );
            } else {
                self.detail(
                    format!("Skill · {name}"),
                    vec![Call::new("skill_detail", json!({ "name": name }))],
                );
            }
        }
    }

    // ── Agent ───────────────────────────────────────────────

    fn agent_key(&mut self, ch: char) {
        match ch {
            'i' | '/' => self.open_form(FormKind::AgentAsk),
            'o' => self.open_form(FormKind::AgentOptions),
            'x' => {
                self.data.agent.transcript.clear();
                self.log_action(
                    Page::Agent,
                    "Clear conversation",
                    "agent_reset",
                    json!({}),
                    false,
                );
            }
            _ => {}
        }
    }

    // ── Diagnostics ─────────────────────────────────────────

    fn diagnostics_key(&mut self, ch: char) {
        match ch {
            's' => self.log_action(
                Page::Diagnostics,
                "Seed demo",
                "seed_demo",
                json!({ "reset": false }),
                true,
            ),
            'x' => {
                self.modal = Some(Modal::Confirm(ConfirmModal::new(
                    "Reset demo data",
                    "Delete seeded demo domains and suites?",
                    ConfirmAction::DemoReset,
                    true,
                )));
            }
            _ => {}
        }
    }

    fn diagnostics_enter(&mut self) {
        let text = match self.data.diagnostics.tab {
            0 => self.selected_check().map(|check| {
                format!(
                    "{}\nStatus: {}\n\n{}",
                    check.name,
                    if check.ok { "ok" } else { "failed" },
                    check.detail
                )
            }),
            1 => self
                .selected_demo()
                .map(|row| format!("{} · {}\n\n{}", row.domain, row.status, row.detail)),
            2 => self.selected_capability().map(|row| {
                format!(
                    "Model: {}\nDomain: {}\nScore: {:.3}\nBest domain: {}",
                    row.model_id, row.domain, row.score, row.best_domain
                )
            }),
            _ => None,
        };
        if let Some(text) = text {
            self.modal = Some(Modal::Detail(DetailModal::new("Diagnostic detail", text)));
        }
    }

    // ── Confirmation handling ───────────────────────────────

    pub fn confirm(&mut self, confirm: ConfirmModal) {
        match confirm.action {
            ConfirmAction::DeleteModel(identifier) => self.log_action(
                Page::Models,
                "Delete model",
                "delete_model",
                json!({ "identifier": identifier }),
                true,
            ),
            ConfirmAction::DeleteDomain(domain_id) => self.log_action(
                Page::Library,
                "Delete domain",
                "delete_domain",
                json!({ "domain_id": domain_id }),
                true,
            ),
            ConfirmAction::DeleteSuite {
                domain_id,
                suite_id,
            } => self.log_action(
                Page::Library,
                "Delete suite",
                "delete_suite",
                json!({ "domain_id": domain_id, "suite_id": suite_id }),
                true,
            ),
            ConfirmAction::RemoveQuestion {
                domain_id,
                suite_id,
                question_id,
            } => self.log_action(
                Page::Library,
                "Remove question",
                "remove_question",
                json!({
                    "domain_id": domain_id,
                    "suite_id": suite_id,
                    "question_id": question_id,
                }),
                true,
            ),
            ConfirmAction::ResetConfidence(model_id) => self.log_action(
                Page::Confidence,
                "Reset confidence",
                "reset_confidence",
                json!({ "model_id": model_id }),
                true,
            ),
            ConfirmAction::RemoveMcp(name) => self.log_action(
                Page::Skills,
                "Remove MCP server",
                "mcp_remove",
                json!({ "name": name }),
                true,
            ),
            ConfirmAction::DemoReset => self.log_action(
                Page::Diagnostics,
                "Reset demo",
                "seed_demo",
                json!({ "reset": true }),
                true,
            ),
        }
    }

    // ── Helpers ─────────────────────────────────────────────

    pub fn log_action(
        &mut self,
        page: Page,
        label: &str,
        method: &str,
        args: serde_json::Value,
        refresh: bool,
    ) {
        self.dispatch_action(page, label, Outcome::Log { refresh }, method, args);
    }

    pub fn detail_action(
        &mut self,
        page: Page,
        label: &str,
        method: &str,
        args: serde_json::Value,
    ) {
        self.dispatch_action(page, label, Outcome::Detail, method, args);
    }

    pub fn dispatch_action(
        &mut self,
        page: Page,
        label: &str,
        outcome: Outcome,
        method: &str,
        args: serde_json::Value,
    ) {
        let calls = vec![Call::new(method, args)];
        let job = PendingJob::Action {
            page,
            outcome,
            label: label.to_string(),
        };
        self.dispatch(calls, job, format!("{label}…"));
    }

    pub fn selected_model(&self) -> Option<&crate::types::ModelItem> {
        let index = self.data.models.installed_state.selected()?;
        self.data.models.installed.get(index)
    }

    pub fn selected_search(&self) -> Option<&crate::types::SearchItem> {
        let index = self.data.models.search_state.selected()?;
        self.data.models.search.get(index)
    }

    pub fn selected_profile(&self) -> Option<&crate::types::RuntimeItem> {
        let index = self.data.runtime.table_state.selected()?;
        self.data.runtime.profiles.get(index)
    }

    pub fn selected_confidence(&self) -> Option<&crate::types::ConfidenceItem> {
        let index = self.data.confidence.table_state.selected()?;
        self.data.confidence.rows.get(index)
    }

    pub fn selected_confidence_domain(&self) -> Option<&crate::types::DomainItem> {
        let index = self.data.confidence.domain_state.selected()?;
        self.data.confidence.domains.get(index)
    }

    pub fn selected_domain(&self) -> Option<&crate::types::DomainItem> {
        let index = if self.data.library.tab == 2 {
            self.data.library.category_state.selected()?
        } else {
            self.data.library.domain_state.selected()?
        };
        self.data.library.domains.get(index)
    }

    pub fn selected_suite(&self) -> Option<&crate::types::SuiteItem> {
        let index = self.data.library.suite_state.selected()?;
        self.data.library.suites.get(index)
    }

    pub fn selected_skill(&self) -> Option<&crate::types::SkillItem> {
        let index = self.data.skills.skill_state.selected()?;
        self.data.skills.skills.get(index)
    }

    pub fn selected_agent_skill(&self) -> Option<&crate::types::SkillItem> {
        let index = self.data.skills.agent_state.selected()?;
        self.data.skills.agents.get(index)
    }

    pub fn selected_mcp(&self) -> Option<&crate::types::McpItem> {
        let index = self.data.skills.mcp_state.selected()?;
        self.data.skills.mcp.get(index)
    }

    pub fn selected_check(&self) -> Option<&crate::types::CheckItem> {
        let index = self.data.diagnostics.check_state.selected()?;
        self.data.diagnostics.checks.get(index)
    }

    pub fn selected_demo(&self) -> Option<&crate::types::DemoItem> {
        let index = self.data.diagnostics.demo_state.selected()?;
        self.data.diagnostics.demo.get(index)
    }

    pub fn selected_capability(&self) -> Option<&crate::types::CapabilityItem> {
        let index = self.data.diagnostics.capability_state.selected()?;
        self.data.diagnostics.capabilities.get(index)
    }
}
