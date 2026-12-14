use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Page {
    Dashboard,
    Models,
    Hardware,
    Runtime,
    Pipelines,
    Confidence,
    Library,
    Config,
    Skills,
    Agent,
    Diagnostics,
    Console,
}

impl Page {
    pub const ALL: [Page; 12] = [
        Page::Dashboard,
        Page::Models,
        Page::Hardware,
        Page::Runtime,
        Page::Pipelines,
        Page::Confidence,
        Page::Library,
        Page::Config,
        Page::Skills,
        Page::Agent,
        Page::Diagnostics,
        Page::Console,
    ];

    pub const fn index(self) -> usize {
        match self {
            Page::Dashboard => 0,
            Page::Models => 1,
            Page::Hardware => 2,
            Page::Runtime => 3,
            Page::Pipelines => 4,
            Page::Confidence => 5,
            Page::Library => 6,
            Page::Config => 7,
            Page::Skills => 8,
            Page::Agent => 9,
            Page::Diagnostics => 10,
            Page::Console => 11,
        }
    }

    pub const fn title(self) -> &'static str {
        match self {
            Page::Dashboard => "Dashboard",
            Page::Models => "Models",
            Page::Hardware => "Hardware",
            Page::Runtime => "Runtime",
            Page::Pipelines => "Pipelines",
            Page::Confidence => "Confidence",
            Page::Library => "Library",
            Page::Config => "Config",
            Page::Skills => "Skills",
            Page::Agent => "Agent",
            Page::Diagnostics => "Diagnostics",
            Page::Console => "Console",
        }
    }

    pub const fn subtitle(self) -> &'static str {
        match self {
            Page::Dashboard => "Status, setup guidance, and recent diagnostics.",
            Page::Models => "Installed models, Hugging Face search, and maintenance.",
            Page::Hardware => "CPU, memory, GPU, llama.cpp capabilities, and validation.",
            Page::Runtime => "Profiles, optimization, validation, and plain chat.",
            Page::Pipelines => "Run multi-model pipelines, inspect status, and view routing hints.",
            Page::Confidence => "Capability scores, domain coverage, and computation.",
            Page::Library => "Domains, suites, questions, and routing categories.",
            Page::Config => "Configuration overview and editable logging/pipeline settings.",
            Page::Skills => "Tool skills, SKILL.md packages, and MCP servers.",
            Page::Agent => "Chat with tools, skills, MCP, memory, and session controls.",
            Page::Diagnostics => "Doctor checks, demo readiness, and capability profiles.",
            Page::Console => "Run any non-interactive Polymind CLI command.",
        }
    }

    pub const fn hotkey(self) -> &'static str {
        match self {
            Page::Dashboard => "1",
            Page::Models => "2",
            Page::Hardware => "3",
            Page::Runtime => "4",
            Page::Pipelines => "5",
            Page::Confidence => "6",
            Page::Library => "7",
            Page::Config => "8",
            Page::Skills => "9",
            Page::Agent => "0",
            Page::Diagnostics => "D",
            Page::Console => "C",
        }
    }

    pub const fn tabs(self) -> &'static [&'static str] {
        match self {
            Page::Models => &["Installed", "Search", "Maintenance"],
            Page::Hardware => &["Overview", "Validation"],
            Page::Runtime => &["Profiles", "Optimize", "Chat"],
            Page::Pipelines => &["Run", "Status", "Suggestions"],
            Page::Confidence => &["Scores", "Domains", "Compute"],
            Page::Library => &["Domains", "Suites & Questions", "Categories"],
            Page::Config => &["Overview", "Get & Set", "Logging", "Pipeline"],
            Page::Skills => &["Tools", "SKILL.md", "MCP"],
            Page::Agent => &["Chat", "Sessions", "Options"],
            Page::Diagnostics => &["Doctor", "Demo", "Capability"],
            _ => &[],
        }
    }

    pub const fn has_tabs(self) -> bool {
        !matches!(self.tabs(), [])
    }
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Summary {
    pub models: u64,
    pub hardware: String,
    pub gpus: u64,
    pub runtime: u64,
    pub confidence: u64,
    pub domains: u64,
    pub skills: u64,
    pub pipeline_ready: bool,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct ModelItem {
    pub id: String,
    pub repo_id: String,
    pub filename: String,
    pub size: String,
    pub quantization: String,
    pub status: String,
    pub path: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct SearchItem {
    pub repo_id: String,
    pub filename: String,
    pub size: String,
    pub quantization: String,
    pub compatibility: String,
    pub downloaded: bool,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct RuntimeItem {
    pub model_id: String,
    pub filename: String,
    pub status: String,
    pub backend: String,
    pub gpu_layers: String,
    pub context: String,
    pub threads: String,
    pub speed: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct ConfidenceItem {
    pub model_id: String,
    pub domain: String,
    pub score: String,
    pub suites: u64,
    pub questions: u64,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct DomainItem {
    pub id: String,
    pub name: String,
    pub description: String,
    pub kind: String,
    pub suites: u64,
    pub questions: u64,
    pub aliases: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct SuiteItem {
    pub domain_id: String,
    pub suite_id: String,
    pub name: String,
    pub difficulty: String,
    pub questions: u64,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct SkillItem {
    pub name: String,
    pub status: String,
    pub source: String,
    pub description: String,
    pub permissions: String,
    pub approval: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct McpItem {
    pub name: String,
    pub transport: String,
    pub tools: String,
    pub status: String,
    pub target: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct CheckItem {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct DemoItem {
    pub domain: String,
    pub status: String,
    pub detail: String,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct CapabilityItem {
    pub model_id: String,
    pub domain: String,
    pub score: f64,
    pub best_domain: String,
}

#[derive(Debug, Clone)]
pub struct AgentOptions {
    pub model_id: String,
    pub tool_mode: String,
    pub max_steps: u64,
    pub read_only: bool,
    pub network: String,
    pub no_mcp: bool,
    pub memory: bool,
    pub session: String,
    pub continue_session: bool,
    pub verbose: bool,
    pub working_dir: String,
}

impl Default for AgentOptions {
    fn default() -> Self {
        Self {
            model_id: String::new(),
            tool_mode: "auto".to_string(),
            max_steps: 0,
            read_only: false,
            network: "inherit".to_string(),
            no_mcp: false,
            memory: true,
            session: String::new(),
            continue_session: false,
            verbose: false,
            working_dir: String::new(),
        }
    }
}

impl AgentOptions {
    pub fn to_json(&self) -> Value {
        json!({
            "model_id": self.model_id,
            "tool_mode": self.tool_mode,
            "max_steps": self.max_steps,
            "read_only": self.read_only,
            "network": self.network,
            "no_mcp": self.no_mcp,
            "memory": self.memory,
            "session": self.session,
            "continue_session": self.continue_session,
            "verbose": self.verbose,
            "working_dir": self.working_dir,
        })
    }

    pub fn summary(&self) -> String {
        format!(
            "Model: {}  ·  Tool mode: {}  ·  Max steps: {}  ·  Read-only: {}\n\
             Network: {}  ·  MCP: {}  ·  Memory: {}  ·  Session: {}\n\
             Continue latest: {}  ·  Verbose: {}  ·  Working dir: {}",
            if self.model_id.is_empty() {
                "auto"
            } else {
                &self.model_id
            },
            self.tool_mode,
            if self.max_steps == 0 {
                "config".to_string()
            } else {
                self.max_steps.to_string()
            },
            yes_no(self.read_only),
            self.network,
            if self.no_mcp { "off" } else { "on" },
            if self.memory { "on" } else { "off" },
            if self.session.is_empty() {
                "not persisted"
            } else {
                &self.session
            },
            yes_no(self.continue_session),
            yes_no(self.verbose),
            if self.working_dir.is_empty() {
                "current"
            } else {
                &self.working_dir
            },
        )
    }
}

pub fn yes_no(value: bool) -> &'static str {
    if value {
        "yes"
    } else {
        "no"
    }
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Call {
    pub method: String,
    pub args: Value,
}

impl Call {
    pub fn new(method: &str, args: Value) -> Self {
        Self {
            method: method.to_string(),
            args,
        }
    }

    pub fn empty(method: &str) -> Self {
        Self::new(method, json!({}))
    }
}

#[derive(Debug, Clone)]
pub struct ItemResult {
    pub result: Result<Value, String>,
}

impl ItemResult {
    pub fn value<T: serde::de::DeserializeOwned>(&self) -> Result<T, String> {
        match &self.result {
            Ok(value) => serde_json::from_value(value.clone())
                .map_err(|error| format!("Invalid response: {error}")),
            Err(error) => Err(error.clone()),
        }
    }
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct ApprovalRequest {
    pub tool: String,
    pub permission: String,
    pub args: Value,
}

#[derive(Debug, Clone, Default)]
pub struct BackendEvent {
    pub id: u64,
    pub items: Vec<ItemResult>,
    pub error: Option<String>,
    pub approval: Option<ApprovalRequest>,
}
