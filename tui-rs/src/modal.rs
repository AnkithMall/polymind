use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::widgets::ListState;
use serde_json::Value;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Choice {
    pub label: String,
    pub value: String,
}

impl Choice {
    pub fn new(label: impl Into<String>, value: impl Into<String>) -> Self {
        Self {
            label: label.into(),
            value: value.into(),
        }
    }
}

#[derive(Debug, Clone)]
pub enum FieldValue {
    Text(String),
    Choice {
        options: Vec<Choice>,
        selected: usize,
    },
    Bool(bool),
}

#[derive(Debug, Clone)]
pub struct Field {
    pub key: &'static str,
    pub label: String,
    pub value: FieldValue,
    pub cursor: usize,
    pub placeholder: String,
}

impl Field {
    pub fn text(key: &'static str, label: impl Into<String>, value: impl Into<String>) -> Self {
        Self {
            key,
            label: label.into(),
            value: FieldValue::Text(value.into()),
            cursor: 0,
            placeholder: String::new(),
        }
    }

    pub fn text_with_placeholder(
        key: &'static str,
        label: impl Into<String>,
        value: impl Into<String>,
        placeholder: impl Into<String>,
    ) -> Self {
        let mut field = Self::text(key, label, value);
        field.placeholder = placeholder.into();
        field.cursor = field.text_len();
        field
    }

    pub fn choice(
        key: &'static str,
        label: impl Into<String>,
        options: Vec<Choice>,
        selected_value: &str,
    ) -> Self {
        let selected = options
            .iter()
            .position(|option| option.value == selected_value)
            .unwrap_or(0);
        Self {
            key,
            label: label.into(),
            value: FieldValue::Choice { options, selected },
            cursor: 0,
            placeholder: String::new(),
        }
    }

    pub fn boolean(key: &'static str, label: impl Into<String>, value: bool) -> Self {
        Self {
            key,
            label: label.into(),
            value: FieldValue::Bool(value),
            cursor: 0,
            placeholder: String::new(),
        }
    }

    fn text_len(&self) -> usize {
        match &self.value {
            FieldValue::Text(value) => value.chars().count(),
            _ => 0,
        }
    }

    pub fn display(&self, focused: bool) -> String {
        let value = match &self.value {
            FieldValue::Text(value) => {
                if focused {
                    let mut displayed = String::new();
                    for (index, ch) in value.chars().enumerate() {
                        if index == self.cursor {
                            displayed.push('|');
                        }
                        displayed.push(ch);
                    }
                    if self.cursor >= value.chars().count() {
                        displayed.push('|');
                    }
                    displayed
                } else if value.is_empty() {
                    self.placeholder.clone()
                } else {
                    value.clone()
                }
            }
            FieldValue::Choice { options, selected } => {
                let label = options
                    .get(*selected)
                    .map(|option| option.label.as_str())
                    .unwrap_or("(none)");
                format!("◀ {label} ▶")
            }
            FieldValue::Bool(value) => {
                if *value {
                    "[x]".to_string()
                } else {
                    "[ ]".to_string()
                }
            }
        };
        if !focused && value.is_empty() {
            self.placeholder.clone()
        } else {
            value
        }
    }

    pub fn text_value(&self) -> Option<&str> {
        match &self.value {
            FieldValue::Text(value) => Some(value),
            _ => None,
        }
    }

    pub fn choice_value(&self) -> Option<&str> {
        match &self.value {
            FieldValue::Choice { options, selected } => {
                options.get(*selected).map(|option| option.value.as_str())
            }
            _ => None,
        }
    }

    pub fn bool_value(&self) -> Option<bool> {
        match &self.value {
            FieldValue::Bool(value) => Some(*value),
            _ => None,
        }
    }

    fn insert(&mut self, ch: char) {
        if let FieldValue::Text(value) = &mut self.value {
            let cursor = self.cursor.min(value.chars().count());
            let byte = byte_index(value, cursor);
            value.insert(byte, ch);
            self.cursor = cursor + 1;
        }
    }

    fn backspace(&mut self) {
        if let FieldValue::Text(value) = &mut self.value {
            if self.cursor == 0 {
                return;
            }
            let from = byte_index(value, self.cursor - 1);
            let to = byte_index(value, self.cursor);
            value.replace_range(from..to, "");
            self.cursor -= 1;
        }
    }

    fn delete(&mut self) {
        if let FieldValue::Text(value) = &mut self.value {
            let from = byte_index(value, self.cursor);
            let to = byte_index(value, self.cursor + 1);
            if from < to {
                value.replace_range(from..to, "");
            }
        }
    }

    fn move_cursor_left(&mut self) {
        self.cursor = self.cursor.saturating_sub(1);
    }

    fn move_cursor_right(&mut self) {
        if let FieldValue::Text(value) = &self.value {
            self.cursor = (self.cursor + 1).min(value.chars().count());
        }
    }

    fn cursor_home(&mut self) {
        self.cursor = 0;
    }

    fn cursor_end(&mut self) {
        self.cursor = self.text_len();
    }

    fn cycle_choice(&mut self, forward: bool) {
        if let FieldValue::Choice { options, selected } = &mut self.value {
            if options.is_empty() {
                return;
            }
            *selected = if forward {
                (*selected + 1) % options.len()
            } else if *selected == 0 {
                options.len() - 1
            } else {
                *selected - 1
            };
        }
    }

    fn toggle_bool(&mut self) {
        if let FieldValue::Bool(value) = &mut self.value {
            *value = !*value;
        }
    }
}

fn byte_index(value: &str, char_index: usize) -> usize {
    value
        .char_indices()
        .nth(char_index)
        .map(|(byte, _)| byte)
        .unwrap_or(value.len())
}

#[derive(Debug, Clone)]
pub enum FormKind {
    ModelSearch,
    ModelDownload,
    ModelScanDirectory,
    ModelMigrate,
    RuntimeOptimize,
    RuntimeChat,
    PipelineRun,
    PipelineQuick,
    ConfidenceCompute,
    DomainCreate,
    DomainEdit { id: String },
    DomainExport { id: String },
    DomainImport,
    SuiteCreate,
    SuiteEdit { domain_id: String, suite_id: String },
    QuestionAdd { domain_id: String, suite_id: String },
    QuestionEdit { domain_id: String, suite_id: String },
    QuestionRemove { domain_id: String, suite_id: String },
    CategoryCreate,
    CategoryClone { id: String },
    ConfigGet,
    ConfigSet,
    LoggingSet,
    PipelineSet,
    SkillTest,
    SkillInstall,
    McpAdd,
    AgentAsk,
    AgentOptions,
    ConsoleCommand,
}

#[derive(Debug, Clone)]
pub struct FormModal {
    pub title: String,
    pub kind: FormKind,
    pub fields: Vec<Field>,
    pub focus: usize,
    pub list_state: ListState,
    pub error: Option<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FormEvent {
    Continue,
    Submit,
    Cancel,
}

impl FormModal {
    pub fn new(title: impl Into<String>, kind: FormKind, fields: Vec<Field>) -> Self {
        let mut list_state = ListState::default();
        list_state.select(Some(0));
        Self {
            title: title.into(),
            kind,
            fields,
            focus: 0,
            list_state,
            error: None,
        }
    }

    pub fn handle_key(&mut self, key: KeyEvent) -> FormEvent {
        if key.modifiers.contains(KeyModifiers::CONTROL) {
            match key.code {
                KeyCode::Char('c') | KeyCode::Char('d') => return FormEvent::Cancel,
                KeyCode::Char('s') => return FormEvent::Submit,
                _ => return FormEvent::Continue,
            }
        }

        match key.code {
            KeyCode::Esc => return FormEvent::Cancel,
            KeyCode::Enter => return FormEvent::Submit,
            KeyCode::Tab | KeyCode::Down => self.next_field(),
            KeyCode::BackTab | KeyCode::Up => self.previous_field(),
            KeyCode::Backspace => self.focus_field().backspace(),
            KeyCode::Delete => self.focus_field().delete(),
            KeyCode::Left => {
                let field = self.focus_field();
                match field.value {
                    FieldValue::Text(_) => field.move_cursor_left(),
                    FieldValue::Choice { .. } => field.cycle_choice(false),
                    FieldValue::Bool(_) => {}
                }
            }
            KeyCode::Right => {
                let field = self.focus_field();
                match field.value {
                    FieldValue::Text(_) => field.move_cursor_right(),
                    FieldValue::Choice { .. } => field.cycle_choice(true),
                    FieldValue::Bool(_) => {}
                }
            }
            KeyCode::Home => self.focus_field().cursor_home(),
            KeyCode::End => self.focus_field().cursor_end(),
            KeyCode::Char(' ') => {
                let field = self.focus_field();
                match field.value {
                    FieldValue::Bool(_) => field.toggle_bool(),
                    FieldValue::Choice { .. } => field.cycle_choice(true),
                    FieldValue::Text(_) => field.insert(' '),
                }
            }
            KeyCode::Char(ch) if !ch.is_control() => self.focus_field().insert(ch),
            _ => {}
        }
        FormEvent::Continue
    }

    fn focus_field(&mut self) -> &mut Field {
        self.focus = self.focus.min(self.fields.len().saturating_sub(1));
        self.list_state.select(Some(self.focus));
        &mut self.fields[self.focus]
    }

    fn next_field(&mut self) {
        if self.fields.is_empty() {
            return;
        }
        self.focus = (self.focus + 1) % self.fields.len();
        self.list_state.select(Some(self.focus));
    }

    fn previous_field(&mut self) {
        if self.fields.is_empty() {
            return;
        }
        self.focus = if self.focus == 0 {
            self.fields.len() - 1
        } else {
            self.focus - 1
        };
        self.list_state.select(Some(self.focus));
    }

    pub fn field(&self, key: &str) -> Option<&Field> {
        self.fields.iter().find(|field| field.key == key)
    }

    pub fn text(&self, key: &str) -> String {
        self.field(key)
            .and_then(Field::text_value)
            .unwrap_or_default()
            .to_string()
    }

    pub fn choice(&self, key: &str) -> String {
        self.field(key)
            .and_then(Field::choice_value)
            .unwrap_or_default()
            .to_string()
    }

    pub fn boolean(&self, key: &str) -> bool {
        self.field(key).and_then(Field::bool_value).unwrap_or(false)
    }

    pub fn integer(&self, key: &str) -> Option<i64> {
        self.text(key).trim().parse::<i64>().ok()
    }

    pub fn require(&self, keys: &[&str]) -> Result<(), String> {
        for key in keys {
            let value = self
                .field(key)
                .map(|field| match &field.value {
                    FieldValue::Text(value) => value.trim().to_string(),
                    FieldValue::Choice { .. } => self.choice(key),
                    FieldValue::Bool(_) => "bool".to_string(),
                })
                .unwrap_or_default();
            if value.is_empty() {
                let label = self
                    .field(key)
                    .map(|field| field.label.clone())
                    .unwrap_or_else(|| (*key).to_string());
                return Err(format!("{label} is required."));
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone)]
pub enum ConfirmAction {
    DeleteModel(String),
    DeleteDomain(String),
    DeleteSuite {
        domain_id: String,
        suite_id: String,
    },
    RemoveQuestion {
        domain_id: String,
        suite_id: String,
        question_id: String,
    },
    ResetConfidence(String),
    RemoveMcp(String),
    DemoReset,
}

#[derive(Debug, Clone)]
pub struct ConfirmModal {
    pub title: String,
    pub message: String,
    pub action: ConfirmAction,
    pub danger: bool,
}

impl ConfirmModal {
    pub fn new(
        title: impl Into<String>,
        message: impl Into<String>,
        action: ConfirmAction,
        danger: bool,
    ) -> Self {
        Self {
            title: title.into(),
            message: message.into(),
            action,
            danger,
        }
    }
}

#[derive(Debug, Clone)]
pub struct DetailModal {
    pub title: String,
    pub text: String,
    pub scroll: u16,
}

impl DetailModal {
    pub fn new(title: impl Into<String>, text: impl Into<String>) -> Self {
        Self {
            title: title.into(),
            text: text.into(),
            scroll: 0,
        }
    }

    pub fn scroll_by(&mut self, delta: i32) {
        self.scroll = if delta < 0 {
            self.scroll.saturating_sub(delta.unsigned_abs() as u16)
        } else {
            self.scroll.saturating_add(delta as u16)
        };
    }
}

#[derive(Debug, Clone)]
pub struct ApprovalModal {
    pub id: u64,
    pub tool: String,
    pub permission: String,
    pub args: Value,
    pub scroll: u16,
}

impl ApprovalModal {
    pub fn new(
        id: u64,
        tool: impl Into<String>,
        permission: impl Into<String>,
        args: Value,
    ) -> Self {
        Self {
            id,
            tool: tool.into(),
            permission: permission.into(),
            args,
            scroll: 0,
        }
    }

    pub fn scroll_by(&mut self, delta: i32) {
        self.scroll = if delta < 0 {
            self.scroll.saturating_sub(delta.unsigned_abs() as u16)
        } else {
            self.scroll.saturating_add(delta as u16)
        };
    }
}

#[derive(Debug, Clone)]
pub enum Modal {
    Form(FormModal),
    Confirm(ConfirmModal),
    Detail(DetailModal),
    Approval(ApprovalModal),
    Help,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn key(code: KeyCode) -> KeyEvent {
        KeyEvent::new(code, KeyModifiers::NONE)
    }

    #[test]
    fn text_field_edits_at_the_cursor() {
        let mut field = Field::text("name", "Name", "abc");
        field.cursor = 3;
        field.insert('d');
        assert_eq!(field.text_value(), Some("abcd"));
        field.backspace();
        assert_eq!(field.text_value(), Some("abc"));
        field.cursor = 1;
        field.delete();
        assert_eq!(field.text_value(), Some("ac"));
    }

    #[test]
    fn form_collects_typed_and_selected_values() {
        let mut form = FormModal::new(
            "Test",
            FormKind::ModelSearch,
            vec![
                Field::text("query", "Query", "qwen"),
                Field::choice(
                    "sort",
                    "Sort",
                    vec![
                        Choice::new("Downloads", "downloads"),
                        Choice::new("Likes", "likes"),
                    ],
                    "likes",
                ),
                Field::boolean("force", "Force", true),
            ],
        );
        assert_eq!(form.text("query"), "qwen");
        assert_eq!(form.choice("sort"), "likes");
        assert!(form.boolean("force"));
        form.handle_key(key(KeyCode::Tab));
        form.handle_key(key(KeyCode::Right));
        assert_eq!(form.choice("sort"), "downloads");
        form.handle_key(key(KeyCode::Tab));
        form.handle_key(key(KeyCode::Char(' ')));
        assert!(!form.boolean("force"));
    }

    #[test]
    fn required_fields_are_validated() {
        let form = FormModal::new(
            "Test",
            FormKind::DomainCreate,
            vec![Field::text("name", "Name", "")],
        );
        assert!(form.require(&["name"]).is_err());
    }

    #[test]
    fn detail_scroll_is_bounded() {
        let mut detail = DetailModal::new("Detail", "body");
        detail.scroll_by(-10);
        assert_eq!(detail.scroll, 0);
        detail.scroll_by(3);
        assert_eq!(detail.scroll, 3);
    }
}
