mod actions;
mod forms;
mod refresh;

use std::collections::HashMap;

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};

use crate::backend::BackendHandle;
use crate::modal::{ApprovalModal, DetailModal, FormEvent, Modal};
use crate::state::Data;
use crate::types::{BackendEvent, Call, ItemResult, Page};
use refresh::refresh_calls;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StatusKind {
    Info,
    Success,
    Error,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Log { refresh: bool },
    Detail,
    ModelSearch,
    Console,
    Agent,
    RuntimeChat,
    ConfigGet,
}

#[derive(Debug, Clone)]
pub(crate) enum PendingJob {
    Refresh(Page),
    Action {
        page: Page,
        outcome: Outcome,
        label: String,
    },
    Detail {
        title: String,
    },
}

pub struct App {
    pub running: bool,
    pub page: Page,
    pub data: Data,
    pub modal: Option<Modal>,
    pub status: String,
    pub status_kind: StatusKind,
    pub busy: bool,
    pub frame: u64,
    pub models_cache: Vec<crate::types::ModelItem>,
    pub domains_cache: Vec<crate::types::DomainItem>,
    backend: BackendHandle,
    pending: HashMap<u64, PendingJob>,
    next_id: u64,
}

impl App {
    pub fn new(backend: BackendHandle) -> Self {
        let mut app = Self {
            running: true,
            page: Page::Dashboard,
            data: Data::default(),
            modal: None,
            status: "Starting Polymind…".to_string(),
            status_kind: StatusKind::Info,
            busy: false,
            frame: 0,
            models_cache: Vec::new(),
            domains_cache: Vec::new(),
            backend,
            pending: HashMap::new(),
            next_id: 1,
        };
        app.refresh(Page::Dashboard);
        app
    }

    pub fn tick(&mut self) {
        self.frame = self.frame.wrapping_add(1);
    }

    pub fn set_status(&mut self, message: impl Into<String>, kind: StatusKind) {
        let message = message.into();
        self.status = message.lines().next().unwrap_or("").to_string();
        self.status_kind = kind;
    }

    pub(crate) fn dispatch(
        &mut self,
        calls: Vec<Call>,
        job: PendingJob,
        status: impl Into<String>,
    ) {
        if calls.is_empty() {
            return;
        }
        let id = self.next_id;
        self.next_id += 1;
        match self.backend.request(id, calls) {
            Ok(()) => {
                self.pending.insert(id, job);
                self.busy = true;
                self.set_status(status, StatusKind::Info);
            }
            Err(error) => self.set_status(error.to_string(), StatusKind::Error),
        }
    }

    pub fn detail(&mut self, title: impl Into<String>, calls: Vec<Call>) {
        self.dispatch(
            calls,
            PendingJob::Detail {
                title: title.into(),
            },
            "Loading details…",
        );
    }

    pub fn poll_backend(&mut self) {
        while let Some(event) = self.backend.try_recv() {
            self.handle_event(event);
        }
        self.busy = !self.pending.is_empty();
    }

    fn handle_event(&mut self, event: BackendEvent) {
        if let Some(approval) = event.approval {
            self.modal = Some(Modal::Approval(ApprovalModal::new(
                event.id,
                approval.tool,
                approval.permission,
                approval.args,
            )));
            self.set_status("Tool approval required", StatusKind::Info);
            return;
        }
        let Some(job) = self.pending.remove(&event.id) else {
            return;
        };
        if let Some(error) = event.error {
            if matches!(self.modal, Some(Modal::Approval(_))) {
                self.modal = None;
            }
            self.set_status(error, StatusKind::Error);
            return;
        }
        match job {
            PendingJob::Refresh(page) => {
                if let Err(error) = self.apply_refresh(page, &event.items) {
                    self.set_status(error, StatusKind::Error);
                } else {
                    let message = format!("{} refreshed", page.title());
                    self.set_status(message, StatusKind::Success);
                }
            }
            PendingJob::Action {
                page,
                outcome,
                label,
            } => self.apply_action(page, outcome, label, &event.items),
            PendingJob::Detail { title } => {
                let text = items_text(&event.items);
                self.modal = Some(Modal::Detail(DetailModal::new(title, text)));
                self.set_status("Details loaded", StatusKind::Success);
            }
        }
    }

    pub fn refresh(&mut self, page: Page) {
        let calls = refresh_calls(page);
        let label = format!("Refreshing {}…", page.title());
        self.dispatch(calls, PendingJob::Refresh(page), label);
    }

    pub fn refresh_current(&mut self) {
        if self.page == Page::Agent || self.page == Page::Console {
            self.set_status(
                "This page has no remote state to refresh.",
                StatusKind::Info,
            );
            return;
        }
        self.refresh(self.page);
        self.data.mark_unloaded(self.page);
    }

    pub fn handle_key(&mut self, key: KeyEvent) {
        if self.modal.is_some() {
            self.handle_modal_key(key);
            return;
        }

        let ctrl = key.modifiers.contains(KeyModifiers::CONTROL);
        match key.code {
            KeyCode::Esc => {
                if self.status_kind == StatusKind::Error {
                    self.set_status("Ready", StatusKind::Info);
                }
            }
            KeyCode::F(1) => self.show_help(),
            KeyCode::Tab => self.next_page(1),
            KeyCode::BackTab => self.next_page(-1),
            KeyCode::Left => self.switch_tab(-1),
            KeyCode::Right => self.switch_tab(1),
            KeyCode::Up => self.navigate(-1),
            KeyCode::Down => self.navigate(1),
            KeyCode::PageUp => self.navigate(-8),
            KeyCode::PageDown => self.navigate(8),
            KeyCode::Home => self.select_home(),
            KeyCode::End => self.select_end(),
            KeyCode::Enter => self.handle_enter(),
            KeyCode::Char('?') => self.show_help(),
            KeyCode::Char('q') if !ctrl => self.running = false,
            KeyCode::Char('r') if !ctrl => self.refresh_current(),
            KeyCode::Char('1') if !ctrl => self.go_to(Page::Dashboard),
            KeyCode::Char('2') if !ctrl => self.go_to(Page::Models),
            KeyCode::Char('3') if !ctrl => self.go_to(Page::Hardware),
            KeyCode::Char('4') if !ctrl => self.go_to(Page::Runtime),
            KeyCode::Char('5') if !ctrl => self.go_to(Page::Pipelines),
            KeyCode::Char('6') if !ctrl => self.go_to(Page::Confidence),
            KeyCode::Char('7') if !ctrl => self.go_to(Page::Library),
            KeyCode::Char('8') if !ctrl => self.go_to(Page::Config),
            KeyCode::Char('9') if !ctrl => self.go_to(Page::Skills),
            KeyCode::Char('0') if !ctrl => self.go_to(Page::Agent),
            KeyCode::Char('D') if !ctrl => self.go_to(Page::Diagnostics),
            KeyCode::Char('C') if !ctrl => self.go_to(Page::Console),
            KeyCode::Char(ch) if !ctrl => self.handle_action_key(ch),
            _ => {}
        }
    }

    fn handle_modal_key(&mut self, key: KeyEvent) {
        let Some(modal) = self.modal.take() else {
            return;
        };
        match modal {
            Modal::Help => {
                if !matches!(
                    key.code,
                    KeyCode::Esc | KeyCode::Char('?') | KeyCode::Char('q')
                ) {
                    self.modal = Some(Modal::Help);
                }
            }
            Modal::Detail(mut detail) => match key.code {
                KeyCode::Esc | KeyCode::Char('q') => {}
                KeyCode::Up => detail.scroll_by(-1),
                KeyCode::Down => detail.scroll_by(1),
                KeyCode::PageUp => detail.scroll_by(-10),
                KeyCode::PageDown => detail.scroll_by(10),
                KeyCode::Home => detail.scroll = 0,
                _ => {}
            },
            Modal::Confirm(confirm) => match key.code {
                KeyCode::Enter | KeyCode::Char('y') | KeyCode::Char('Y') => {
                    self.confirm(confirm);
                }
                KeyCode::Esc | KeyCode::Char('n') | KeyCode::Char('N') => {}
                _ => self.modal = Some(Modal::Confirm(confirm)),
            },
            Modal::Approval(mut approval) => match key.code {
                KeyCode::Enter | KeyCode::Char('y') | KeyCode::Char('Y') => {
                    self.respond_approval(&approval, "once");
                }
                KeyCode::Char('a') | KeyCode::Char('A') => {
                    self.respond_approval(&approval, "always");
                }
                KeyCode::Esc | KeyCode::Char('n') | KeyCode::Char('N') => {
                    self.respond_approval(&approval, "deny");
                }
                KeyCode::Up => {
                    approval.scroll_by(-1);
                    self.modal = Some(Modal::Approval(approval));
                }
                KeyCode::Down => {
                    approval.scroll_by(1);
                    self.modal = Some(Modal::Approval(approval));
                }
                KeyCode::PageUp => {
                    approval.scroll_by(-10);
                    self.modal = Some(Modal::Approval(approval));
                }
                KeyCode::PageDown => {
                    approval.scroll_by(10);
                    self.modal = Some(Modal::Approval(approval));
                }
                KeyCode::Home => {
                    approval.scroll = 0;
                    self.modal = Some(Modal::Approval(approval));
                }
                _ => self.modal = Some(Modal::Approval(approval)),
            },
            Modal::Form(mut form) => match form.handle_key(key) {
                FormEvent::Cancel => {}
                FormEvent::Continue => self.modal = Some(Modal::Form(form)),
                FormEvent::Submit => match self.submit_form(&form) {
                    Ok(()) => {}
                    Err(error) => {
                        form.error = Some(error);
                        self.modal = Some(Modal::Form(form));
                    }
                },
            },
        }
    }

    fn respond_approval(&mut self, approval: &ApprovalModal, decision: &str) {
        match self.backend.respond_approval(approval.id, decision) {
            Ok(()) => {
                self.modal = None;
                let status = match decision {
                    "once" => "Tool approved for this call",
                    "always" => "Tool approved for this session",
                    _ => "Tool denied",
                };
                self.set_status(status, StatusKind::Info);
            }
            Err(error) => {
                self.set_status(error.to_string(), StatusKind::Error);
                self.modal = Some(Modal::Approval(approval.clone()));
            }
        }
    }

    pub fn show_help(&mut self) {
        self.modal = Some(Modal::Help);
    }

    fn go_to(&mut self, page: Page) {
        if self.page == page {
            return;
        }
        self.page = page;
        self.status = format!("{} · {}", page.title(), page.subtitle());
        self.status_kind = StatusKind::Info;
        let loaded = self.page_loaded(page);
        if !loaded && page != Page::Agent && page != Page::Console {
            self.refresh(page);
        }
    }

    fn next_page(&mut self, delta: i32) {
        let current = self.page.index() as i32;
        let len = Page::ALL.len() as i32;
        let next = (current + delta).rem_euclid(len) as usize;
        self.go_to(Page::ALL[next]);
    }

    pub fn fail(&mut self, message: impl Into<String>) {
        self.set_status(message, StatusKind::Error);
    }

    fn navigate(&mut self, delta: i32) {
        let step = delta.unsigned_abs() as u16;
        match self.page {
            Page::Console => scroll_from_bottom(&mut self.data.console.scroll, step, delta),
            Page::Agent if self.data.agent.tab == 0 => {
                scroll_from_bottom(&mut self.data.agent.scroll, step, delta)
            }
            Page::Agent => scroll_from_top(&mut self.data.agent.info_scroll, step, delta),
            Page::Hardware => scroll_from_top(&mut self.data.hardware.scroll, step, delta),
            Page::Pipelines => scroll_from_top(&mut self.data.pipelines.scroll, step, delta),
            Page::Config => scroll_from_top(&mut self.data.config.scroll, step, delta),
            Page::Runtime if self.data.runtime.tab == 2 => {
                scroll_from_bottom(&mut self.data.runtime.chat_scroll, step, delta)
            }
            _ => self.select_delta(delta),
        }
    }

    pub fn select_home(&mut self) {
        match self.page {
            Page::Console => self.data.console.scroll = u16::MAX,
            Page::Agent if self.data.agent.tab == 0 => self.data.agent.scroll = u16::MAX,
            Page::Agent => self.data.agent.info_scroll = 0,
            Page::Hardware => self.data.hardware.scroll = 0,
            Page::Pipelines => self.data.pipelines.scroll = 0,
            Page::Config => self.data.config.scroll = 0,
            Page::Runtime if self.data.runtime.tab == 2 => {
                self.data.runtime.chat_scroll = u16::MAX;
            }
            _ => {
                if let Some(state) = self.active_state_mut() {
                    state.select(Some(0));
                }
            }
        }
    }

    pub fn select_end(&mut self) {
        match self.page {
            Page::Console => self.data.console.scroll = 0,
            Page::Agent if self.data.agent.tab == 0 => self.data.agent.scroll = 0,
            Page::Agent => self.data.agent.info_scroll = u16::MAX,
            Page::Hardware => self.data.hardware.scroll = u16::MAX,
            Page::Pipelines => self.data.pipelines.scroll = u16::MAX,
            Page::Config => self.data.config.scroll = u16::MAX,
            Page::Runtime if self.data.runtime.tab == 2 => {
                self.data.runtime.chat_scroll = 0;
            }
            _ => {
                let len = self.active_len();
                if let Some(state) = self.active_state_mut() {
                    if len > 0 {
                        state.select(Some(len - 1));
                    }
                }
            }
        }
    }
}

fn scroll_from_top(value: &mut u16, step: u16, delta: i32) {
    *value = if delta < 0 {
        value.saturating_sub(step)
    } else {
        value.saturating_add(step)
    };
}

fn scroll_from_bottom(value: &mut u16, step: u16, delta: i32) {
    *value = if delta < 0 {
        value.saturating_add(step)
    } else {
        value.saturating_sub(step)
    };
}

pub fn items_text(items: &[ItemResult]) -> String {
    let mut lines = Vec::new();
    for item in items {
        match &item.result {
            Ok(value) => match value {
                serde_json::Value::String(text) => lines.push(text.clone()),
                other => lines.push(
                    serde_json::to_string_pretty(other).unwrap_or_else(|_| other.to_string()),
                ),
            },
            Err(error) => lines.push(format!("Error: {error}")),
        }
    }
    if lines.is_empty() {
        "No data returned.".to_string()
    } else {
        lines.join("\n")
    }
}

pub fn collect_outputs(items: &[ItemResult]) -> Result<String, String> {
    let mut lines = Vec::new();
    let mut error = None;
    for item in items {
        match &item.result {
            Ok(value) => match value {
                serde_json::Value::String(text) => {
                    if !text.is_empty() {
                        lines.push(text.clone());
                    }
                }
                serde_json::Value::Null => {}
                other => lines.push(
                    serde_json::to_string_pretty(other).unwrap_or_else(|_| other.to_string()),
                ),
            },
            Err(message) => error = Some(message.clone()),
        }
    }
    if let Some(error) = error {
        return Err(error);
    }
    Ok(if lines.is_empty() {
        "Done.".to_string()
    } else {
        lines.join("\n")
    })
}
