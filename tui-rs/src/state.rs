use ratatui::widgets::TableState;

use crate::types::{
    AgentOptions, CapabilityItem, CheckItem, ConfidenceItem, DemoItem, DomainItem, McpItem,
    ModelItem, RuntimeItem, SearchItem, SkillItem, SuiteItem, Summary,
};

#[derive(Debug, Clone)]
pub struct TranscriptEntry {
    pub role: &'static str,
    pub content: String,
}

#[derive(Debug, Default)]
pub struct DashboardData {
    pub summary: Option<Summary>,
    pub checks: Vec<CheckItem>,
    pub doctor_state: TableState,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct ModelsData {
    pub tab: usize,
    pub installed: Vec<ModelItem>,
    pub search: Vec<SearchItem>,
    pub installed_state: TableState,
    pub search_state: TableState,
    pub log: Vec<String>,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct HardwareData {
    pub tab: usize,
    pub summary: String,
    pub log: Vec<String>,
    pub scroll: u16,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct RuntimeData {
    pub tab: usize,
    pub profiles: Vec<RuntimeItem>,
    pub table_state: TableState,
    pub log: Vec<String>,
    pub chat: Vec<TranscriptEntry>,
    pub chat_scroll: u16,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct PipelinesData {
    pub tab: usize,
    pub status: String,
    pub suggestions: String,
    pub log: Vec<String>,
    pub scroll: u16,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct ConfidenceData {
    pub tab: usize,
    pub rows: Vec<ConfidenceItem>,
    pub domains: Vec<DomainItem>,
    pub table_state: TableState,
    pub domain_state: TableState,
    pub log: Vec<String>,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct LibraryData {
    pub tab: usize,
    pub domains: Vec<DomainItem>,
    pub suites: Vec<SuiteItem>,
    pub domain_state: TableState,
    pub suite_state: TableState,
    pub category_state: TableState,
    pub log: Vec<String>,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct ConfigData {
    pub tab: usize,
    pub overview: String,
    pub logging: String,
    pub pipeline: String,
    pub get_output: String,
    pub log: Vec<String>,
    pub scroll: u16,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct SkillsData {
    pub tab: usize,
    pub skills: Vec<SkillItem>,
    pub agents: Vec<SkillItem>,
    pub mcp: Vec<McpItem>,
    pub skill_state: TableState,
    pub agent_state: TableState,
    pub mcp_state: TableState,
    pub status: String,
    pub log: Vec<String>,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct AgentData {
    pub tab: usize,
    pub options: AgentOptions,
    pub transcript: Vec<TranscriptEntry>,
    pub scroll: u16,
    pub info_scroll: u16,
}

#[derive(Debug, Default)]
pub struct DiagnosticsData {
    pub tab: usize,
    pub checks: Vec<CheckItem>,
    pub demo: Vec<DemoItem>,
    pub capabilities: Vec<CapabilityItem>,
    pub check_state: TableState,
    pub demo_state: TableState,
    pub capability_state: TableState,
    pub log: Vec<String>,
    pub loaded: bool,
}

#[derive(Debug, Default)]
pub struct ConsoleData {
    pub lines: Vec<String>,
    pub scroll: u16,
}

#[derive(Debug, Default)]
pub struct Data {
    pub dashboard: DashboardData,
    pub models: ModelsData,
    pub hardware: HardwareData,
    pub runtime: RuntimeData,
    pub pipelines: PipelinesData,
    pub confidence: ConfidenceData,
    pub library: LibraryData,
    pub config: ConfigData,
    pub skills: SkillsData,
    pub agent: AgentData,
    pub diagnostics: DiagnosticsData,
    pub console: ConsoleData,
}

impl Data {
    pub fn mark_unloaded(&mut self, page: crate::types::Page) {
        use crate::types::Page;
        match page {
            Page::Dashboard => self.dashboard.loaded = false,
            Page::Models => self.models.loaded = false,
            Page::Hardware => self.hardware.loaded = false,
            Page::Runtime => self.runtime.loaded = false,
            Page::Pipelines => self.pipelines.loaded = false,
            Page::Confidence => self.confidence.loaded = false,
            Page::Library => self.library.loaded = false,
            Page::Config => self.config.loaded = false,
            Page::Skills => self.skills.loaded = false,
            Page::Agent => {}
            Page::Diagnostics => self.diagnostics.loaded = false,
            Page::Console => {}
        }
    }

    pub fn push_log(&mut self, page: crate::types::Page, line: String) {
        use crate::types::Page;
        let log = match page {
            Page::Models => Some(&mut self.models.log),
            Page::Hardware => Some(&mut self.hardware.log),
            Page::Runtime => Some(&mut self.runtime.log),
            Page::Pipelines => Some(&mut self.pipelines.log),
            Page::Confidence => Some(&mut self.confidence.log),
            Page::Library => Some(&mut self.library.log),
            Page::Config => Some(&mut self.config.log),
            Page::Skills => Some(&mut self.skills.log),
            Page::Diagnostics => Some(&mut self.diagnostics.log),
            Page::Dashboard => None,
            Page::Agent => None,
            Page::Console => None,
        };
        if let Some(log) = log {
            push_capped(log, line, 200);
        }
    }
}

pub fn push_capped(lines: &mut Vec<String>, line: String, cap: usize) {
    for part in line.lines() {
        lines.push(part.to_string());
    }
    if lines.len() > cap {
        let overflow = lines.len() - cap;
        lines.drain(0..overflow);
    }
}

pub fn clamp_selection(state: &mut TableState, len: usize) {
    if len == 0 {
        state.select(None);
        return;
    }
    let selected = state.selected().unwrap_or(0).min(len - 1);
    state.select(Some(selected));
}

pub fn move_selection(state: &mut TableState, len: usize, delta: i32) {
    if len == 0 {
        state.select(None);
        return;
    }
    let current = state.selected().unwrap_or(0) as i32;
    let next = (current + delta).clamp(0, len as i32 - 1);
    state.select(Some(next as usize));
}
