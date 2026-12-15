use serde::de::DeserializeOwned;
use serde_json::json;

use crate::state::{clamp_selection, move_selection, Data};
use crate::types::{
    Call, CapabilityItem, CheckItem, ConfidenceItem, DemoItem, DomainItem, ItemResult, McpItem,
    ModelItem, Page, RuntimeItem, SkillItem, SuiteItem, Summary,
};

pub fn refresh_calls(page: Page) -> Vec<Call> {
    match page {
        Page::Dashboard => vec![
            Call::empty("summary"),
            Call::empty("doctor"),
            Call::empty("list_models"),
        ],
        Page::Models => vec![Call::empty("list_models")],
        Page::Hardware => vec![Call::empty("hardware_summary")],
        Page::Runtime => vec![Call::empty("runtime_profiles")],
        Page::Pipelines => vec![
            Call::empty("pipeline_status"),
            Call::empty("pipeline_suggestions"),
        ],
        Page::Confidence => vec![Call::empty("confidence_rows"), Call::empty("domains")],
        Page::Library => vec![Call::empty("domains"), Call::empty("suites")],
        Page::Config => vec![
            Call::empty("config_overview"),
            Call::empty("logging_summary"),
            Call::empty("pipeline_summary"),
        ],
        Page::Skills => vec![
            Call::empty("skills"),
            Call::empty("agent_skills"),
            Call::empty("mcp_servers"),
            Call::empty("skills_status"),
        ],
        Page::Diagnostics => vec![
            Call::empty("doctor"),
            Call::empty("demo_rows"),
            Call::empty("capability_rows"),
        ],
        Page::Agent | Page::Console => Vec::new(),
    }
}

pub fn page_loaded(data: &Data, page: Page) -> bool {
    match page {
        Page::Dashboard => data.dashboard.loaded,
        Page::Models => data.models.loaded,
        Page::Hardware => data.hardware.loaded,
        Page::Runtime => data.runtime.loaded,
        Page::Pipelines => data.pipelines.loaded,
        Page::Confidence => data.confidence.loaded,
        Page::Library => data.library.loaded,
        Page::Config => data.config.loaded,
        Page::Skills => data.skills.loaded,
        Page::Agent | Page::Console => true,
        Page::Diagnostics => data.diagnostics.loaded,
    }
}

pub fn parse<T: DeserializeOwned>(item: &ItemResult) -> Result<T, String> {
    item.value::<T>()
}

impl super::App {
    pub fn page_loaded(&self, page: Page) -> bool {
        page_loaded(&self.data, page)
    }

    pub fn apply_refresh(&mut self, page: Page, items: &[ItemResult]) -> Result<(), String> {
        match page {
            Page::Dashboard => {
                let summary: Summary = parse(item_at(items, 0)?)?;
                self.data.dashboard.summary = Some(summary);
                self.data.dashboard.checks = parse::<Vec<CheckItem>>(item_at(items, 1)?)?;
                clamp_selection(
                    &mut self.data.dashboard.doctor_state,
                    self.data.dashboard.checks.len(),
                );
                if let Some(item) = items.get(2) {
                    if let Ok(models) = parse::<Vec<ModelItem>>(item) {
                        self.models_cache = models;
                    }
                }
                self.data.dashboard.loaded = true;
            }
            Page::Models => {
                let models = parse::<Vec<ModelItem>>(item_at(items, 0)?)?;
                self.models_cache = models.clone();
                self.data.models.installed = models;
                clamp_selection(
                    &mut self.data.models.installed_state,
                    self.data.models.installed.len(),
                );
                self.data.models.loaded = true;
            }
            Page::Hardware => {
                self.data.hardware.summary = parse::<String>(item_at(items, 0)?)?;
                self.data.hardware.loaded = true;
            }
            Page::Runtime => {
                let profiles = parse::<Vec<RuntimeItem>>(item_at(items, 0)?)?;
                self.data.runtime.profiles = profiles;
                clamp_selection(
                    &mut self.data.runtime.table_state,
                    self.data.runtime.profiles.len(),
                );
                self.data.runtime.loaded = true;
            }
            Page::Pipelines => {
                self.data.pipelines.status = parse::<String>(item_at(items, 0)?)?;
                self.data.pipelines.suggestions = parse::<String>(item_at(items, 1)?)?;
                self.data.pipelines.loaded = true;
            }
            Page::Confidence => {
                let rows = parse::<Vec<ConfidenceItem>>(item_at(items, 0)?)?;
                let domains = parse::<Vec<DomainItem>>(item_at(items, 1)?)?;
                self.data.confidence.rows = rows;
                self.data.confidence.domains = domains.clone();
                self.domains_cache = domains;
                clamp_selection(
                    &mut self.data.confidence.table_state,
                    self.data.confidence.rows.len(),
                );
                clamp_selection(
                    &mut self.data.confidence.domain_state,
                    self.data.confidence.domains.len(),
                );
                self.data.confidence.loaded = true;
            }
            Page::Library => {
                let domains = parse::<Vec<DomainItem>>(item_at(items, 0)?)?;
                let suites = parse::<Vec<SuiteItem>>(item_at(items, 1)?)?;
                self.data.library.domains = domains.clone();
                self.data.library.suites = suites;
                self.domains_cache = domains;
                clamp_selection(
                    &mut self.data.library.domain_state,
                    self.data.library.domains.len(),
                );
                clamp_selection(
                    &mut self.data.library.category_state,
                    self.data.library.domains.len(),
                );
                clamp_selection(
                    &mut self.data.library.suite_state,
                    self.data.library.suites.len(),
                );
                self.data.library.loaded = true;
            }
            Page::Config => {
                self.data.config.overview = parse::<String>(item_at(items, 0)?)?;
                self.data.config.logging = parse::<String>(item_at(items, 1)?)?;
                self.data.config.pipeline = parse::<String>(item_at(items, 2)?)?;
                self.data.config.loaded = true;
            }
            Page::Skills => {
                self.data.skills.skills = parse::<Vec<SkillItem>>(item_at(items, 0)?)?;
                self.data.skills.agents = parse::<Vec<SkillItem>>(item_at(items, 1)?)?;
                self.data.skills.mcp = parse::<Vec<McpItem>>(item_at(items, 2)?)?;
                self.data.skills.status = parse::<String>(item_at(items, 3)?)?;
                clamp_selection(
                    &mut self.data.skills.skill_state,
                    self.data.skills.skills.len(),
                );
                clamp_selection(
                    &mut self.data.skills.agent_state,
                    self.data.skills.agents.len(),
                );
                clamp_selection(&mut self.data.skills.mcp_state, self.data.skills.mcp.len());
                self.data.skills.loaded = true;
            }
            Page::Diagnostics => {
                self.data.diagnostics.checks = parse::<Vec<CheckItem>>(item_at(items, 0)?)?;
                self.data.diagnostics.demo = parse::<Vec<DemoItem>>(item_at(items, 1)?)?;
                self.data.diagnostics.capabilities =
                    parse::<Vec<CapabilityItem>>(item_at(items, 2)?)?;
                clamp_selection(
                    &mut self.data.diagnostics.check_state,
                    self.data.diagnostics.checks.len(),
                );
                clamp_selection(
                    &mut self.data.diagnostics.demo_state,
                    self.data.diagnostics.demo.len(),
                );
                clamp_selection(
                    &mut self.data.diagnostics.capability_state,
                    self.data.diagnostics.capabilities.len(),
                );
                self.data.diagnostics.loaded = true;
            }
            Page::Agent | Page::Console => {}
        }
        Ok(())
    }

    pub fn apply_action(
        &mut self,
        page: Page,
        outcome: super::Outcome,
        label: String,
        items: &[ItemResult],
    ) {
        let refresh = matches!(outcome, super::Outcome::Log { refresh: true })
            || matches!(outcome, super::Outcome::ModelSearch);

        match outcome {
            super::Outcome::Log { .. } => match super::collect_outputs(items) {
                Ok(text) => {
                    self.data.push_log(page, label.to_string());
                    self.data.push_log(page, text);
                    self.set_status(format!("{label} finished"), super::StatusKind::Success);
                }
                Err(error) => self.set_status(error, super::StatusKind::Error),
            },
            super::Outcome::Detail => {
                let text = super::items_text(items);
                self.modal = Some(crate::modal::Modal::Detail(crate::modal::DetailModal::new(
                    label, text,
                )));
            }
            super::Outcome::ModelSearch => {
                let parsed = match items.first() {
                    Some(item) => parse::<Vec<crate::types::SearchItem>>(item),
                    None => Err("No search results.".to_string()),
                };
                match parsed {
                    Ok(results) => {
                        self.data.models.search = results;
                        self.data.models.tab = 1;
                        clamp_selection(
                            &mut self.data.models.search_state,
                            self.data.models.search.len(),
                        );
                        let count = self.data.models.search.len();
                        self.set_status(
                            format!("{label}: {count} result(s)"),
                            super::StatusKind::Success,
                        );
                    }
                    Err(error) => self.set_status(error, super::StatusKind::Error),
                }
            }
            super::Outcome::Console => match super::collect_outputs(items) {
                Ok(text) => {
                    crate::state::push_capped(
                        &mut self.data.console.lines,
                        format!("$ {label}"),
                        500,
                    );
                    crate::state::push_capped(&mut self.data.console.lines, text, 500);
                    self.data.console.scroll = 0;
                    self.set_status("Command finished", super::StatusKind::Success);
                }
                Err(error) => {
                    crate::state::push_capped(
                        &mut self.data.console.lines,
                        format!("$ {label}\nError: {error}"),
                        500,
                    );
                    self.set_status(error, super::StatusKind::Error);
                }
            },
            super::Outcome::Agent => match super::collect_outputs(items) {
                Ok(text) => {
                    self.data
                        .agent
                        .transcript
                        .push(crate::state::TranscriptEntry {
                            role: "assistant",
                            content: text,
                        });
                    self.data.agent.scroll = 0;
                    self.set_status("Agent replied", super::StatusKind::Success);
                }
                Err(error) => {
                    self.data
                        .agent
                        .transcript
                        .push(crate::state::TranscriptEntry {
                            role: "error",
                            content: error.clone(),
                        });
                    self.set_status(error, super::StatusKind::Error);
                }
            },
            super::Outcome::RuntimeChat => match super::collect_outputs(items) {
                Ok(text) => {
                    self.data.runtime.chat.push(crate::state::TranscriptEntry {
                        role: "assistant",
                        content: text,
                    });
                    self.set_status("Model replied", super::StatusKind::Success);
                }
                Err(error) => self.set_status(error, super::StatusKind::Error),
            },
            super::Outcome::ConfigGet => match super::collect_outputs(items) {
                Ok(text) => {
                    self.data.config.get_output = text.clone();
                    self.data.config.tab = 1;
                    self.modal = Some(crate::modal::Modal::Detail(crate::modal::DetailModal::new(
                        label, text,
                    )));
                    self.set_status("Value loaded", super::StatusKind::Success);
                }
                Err(error) => self.set_status(error, super::StatusKind::Error),
            },
        }

        if refresh {
            self.refresh(page);
        }
    }

    pub fn active_state_mut(&mut self) -> Option<&mut ratatui::widgets::TableState> {
        match self.page {
            Page::Models if self.data.models.tab == 0 => {
                Some(&mut self.data.models.installed_state)
            }
            Page::Models if self.data.models.tab == 1 => Some(&mut self.data.models.search_state),
            Page::Runtime => Some(&mut self.data.runtime.table_state),
            Page::Confidence if self.data.confidence.tab == 0 => {
                Some(&mut self.data.confidence.table_state)
            }
            Page::Confidence if self.data.confidence.tab == 1 => {
                Some(&mut self.data.confidence.domain_state)
            }
            Page::Library if self.data.library.tab == 0 => {
                Some(&mut self.data.library.domain_state)
            }
            Page::Library if self.data.library.tab == 1 => Some(&mut self.data.library.suite_state),
            Page::Library if self.data.library.tab == 2 => {
                Some(&mut self.data.library.category_state)
            }
            Page::Skills if self.data.skills.tab == 0 => Some(&mut self.data.skills.skill_state),
            Page::Skills if self.data.skills.tab == 1 => Some(&mut self.data.skills.agent_state),
            Page::Skills if self.data.skills.tab == 2 => Some(&mut self.data.skills.mcp_state),
            Page::Diagnostics if self.data.diagnostics.tab == 0 => {
                Some(&mut self.data.diagnostics.check_state)
            }
            Page::Diagnostics if self.data.diagnostics.tab == 1 => {
                Some(&mut self.data.diagnostics.demo_state)
            }
            Page::Diagnostics if self.data.diagnostics.tab == 2 => {
                Some(&mut self.data.diagnostics.capability_state)
            }
            _ => None,
        }
    }

    pub fn active_len(&self) -> usize {
        match self.page {
            Page::Models if self.data.models.tab == 0 => self.data.models.installed.len(),
            Page::Models if self.data.models.tab == 1 => self.data.models.search.len(),
            Page::Runtime => self.data.runtime.profiles.len(),
            Page::Confidence if self.data.confidence.tab == 0 => self.data.confidence.rows.len(),
            Page::Confidence if self.data.confidence.tab == 1 => self.data.confidence.domains.len(),
            Page::Library if self.data.library.tab == 0 => self.data.library.domains.len(),
            Page::Library if self.data.library.tab == 1 => self.data.library.suites.len(),
            Page::Library if self.data.library.tab == 2 => self.data.library.domains.len(),
            Page::Skills if self.data.skills.tab == 0 => self.data.skills.skills.len(),
            Page::Skills if self.data.skills.tab == 1 => self.data.skills.agents.len(),
            Page::Skills if self.data.skills.tab == 2 => self.data.skills.mcp.len(),
            Page::Diagnostics if self.data.diagnostics.tab == 0 => {
                self.data.diagnostics.checks.len()
            }
            Page::Diagnostics if self.data.diagnostics.tab == 1 => self.data.diagnostics.demo.len(),
            Page::Diagnostics if self.data.diagnostics.tab == 2 => {
                self.data.diagnostics.capabilities.len()
            }
            _ => 0,
        }
    }

    pub fn select_delta(&mut self, delta: i32) {
        let len = self.active_len();
        if let Some(state) = self.active_state_mut() {
            move_selection(state, len, delta);
        }
    }
}

fn item_at(items: &[ItemResult], index: usize) -> Result<&ItemResult, String> {
    items
        .get(index)
        .ok_or_else(|| format!("Backend response is missing item {index}."))
}

pub fn model_choices(models: &[ModelItem]) -> Vec<crate::modal::Choice> {
    let mut choices = vec![crate::modal::Choice::new("Auto-select", "")];
    choices.extend(models.iter().map(|model| {
        crate::modal::Choice::new(
            format!("{}: {}", model.id, model.filename),
            model.id.clone(),
        )
    }));
    choices
}

pub fn domain_choices(domains: &[DomainItem]) -> Vec<crate::modal::Choice> {
    let mut choices = vec![crate::modal::Choice::new("All domains", "")];
    choices.extend(
        domains
            .iter()
            .map(|domain| crate::modal::Choice::new(domain.name.clone(), domain.id.clone())),
    );
    choices
}

pub fn roles_json(roles: &[(&str, String)]) -> serde_json::Value {
    let mut map = serde_json::Map::new();
    for (role, model) in roles {
        if !model.is_empty() {
            map.insert((*role).to_string(), json!(model));
        }
    }
    serde_json::Value::Object(map)
}
