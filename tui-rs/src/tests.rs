use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::backend::TestBackend;
use ratatui::Terminal;

use crate::app::App;
use crate::backend::BackendHandle;
use crate::modal::{
    ApprovalModal, ConfirmAction, ConfirmModal, DetailModal, FieldValue, FormKind, Modal,
};
use crate::types::Page;
use serde_json::json;

fn app() -> App {
    App::new(BackendHandle::dummy())
}

fn key(code: KeyCode) -> KeyEvent {
    KeyEvent::new(code, KeyModifiers::NONE)
}

#[test]
fn every_page_renders_without_panicking() {
    let mut app = app();
    let backend = TestBackend::new(120, 40);
    let mut terminal = Terminal::new(backend).expect("test terminal");
    for page in Page::ALL {
        app.page = page;
        terminal
            .draw(|frame| crate::ui::draw(frame, &mut app))
            .expect("draw page");
        for tab in 0..page.tabs().len().max(1) {
            app.set_current_tab(tab.min(page.tabs().len().saturating_sub(1)));
            terminal
                .draw(|frame| crate::ui::draw(frame, &mut app))
                .expect("draw tab");
        }
    }
    let buffer = terminal.backend().buffer();
    let text = buffer
        .content()
        .iter()
        .map(|cell| cell.symbol())
        .collect::<String>();
    assert!(text.contains("POLYMIND"));
}

#[test]
fn every_modal_renders_without_panicking() {
    let mut app = app();
    let backend = TestBackend::new(100, 36);
    let mut terminal = Terminal::new(backend).expect("test terminal");

    app.modal = Some(Modal::Help);
    terminal
        .draw(|frame| crate::ui::draw(frame, &mut app))
        .expect("draw help");

    app.modal = Some(Modal::Detail(DetailModal::new(
        "Detail",
        "line one\nline two",
    )));
    terminal
        .draw(|frame| crate::ui::draw(frame, &mut app))
        .expect("draw detail");

    app.modal = Some(Modal::Confirm(ConfirmModal::new(
        "Delete",
        "Delete everything?",
        ConfirmAction::DeleteModel("m1".to_string()),
        true,
    )));
    terminal
        .draw(|frame| crate::ui::draw(frame, &mut app))
        .expect("draw confirm");

    app.modal = Some(Modal::Approval(ApprovalModal::new(
        4,
        "write_file",
        "fs_write",
        json!({"path": "/tmp/outside.txt", "content": "hello"}),
    )));
    terminal
        .draw(|frame| crate::ui::draw(frame, &mut app))
        .expect("draw approval");

    app.open_form(FormKind::DomainCreate);
    terminal
        .draw(|frame| crate::ui::draw(frame, &mut app))
        .expect("draw form");
}

#[test]
fn navigation_keys_switch_pages_and_tabs() {
    let mut app = app();
    app.handle_key(key(KeyCode::Char('2')));
    assert_eq!(app.page, Page::Models);

    let tab = app.current_tab();
    app.handle_key(key(KeyCode::Right));
    assert_ne!(app.current_tab(), tab);

    app.handle_key(key(KeyCode::Tab));
    assert_eq!(app.page, Page::Hardware);

    app.handle_key(key(KeyCode::BackTab));
    assert_eq!(app.page, Page::Models);

    app.handle_key(key(KeyCode::Char('D')));
    assert_eq!(app.page, Page::Diagnostics);
    app.handle_key(key(KeyCode::Char('C')));
    assert_eq!(app.page, Page::Console);
}

#[test]
fn form_typing_and_submit_dispatches_an_action() {
    let mut app = app();
    app.open_form(FormKind::DomainCreate);
    assert!(matches!(app.modal, Some(Modal::Form(_))));

    for ch in "custom".chars() {
        app.handle_key(key(KeyCode::Char(ch)));
    }
    app.handle_key(key(KeyCode::Tab));
    for ch in "Custom".chars() {
        app.handle_key(key(KeyCode::Char(ch)));
    }
    app.handle_key(key(KeyCode::Enter));

    assert!(app.modal.is_none());
    assert!(app.busy);
    assert!(app.status.contains("Create domain"));
}

#[test]
fn invalid_form_keeps_the_modal_open_with_an_error() {
    let mut app = app();
    app.open_form(FormKind::DomainCreate);
    app.handle_key(key(KeyCode::Enter));
    match app.modal {
        Some(Modal::Form(form)) => {
            assert!(form.error.is_some());
        }
        other => panic!("expected a form modal, got {other:?}"),
    }
}

#[test]
fn confirm_modal_executes_the_action_on_enter() {
    let mut app = app();
    app.modal = Some(Modal::Confirm(ConfirmModal::new(
        "Delete",
        "Delete everything?",
        ConfirmAction::DeleteModel("m1".to_string()),
        true,
    )));
    app.handle_key(key(KeyCode::Enter));
    assert!(app.modal.is_none());
    assert!(app.busy);
    assert!(app.status.contains("Delete model"));
}

#[test]
fn approval_modal_accepts_and_denies_tool_calls() {
    let mut app = app();
    app.modal = Some(Modal::Approval(ApprovalModal::new(
        1,
        "shell",
        "shell",
        json!({"command": "git status"}),
    )));
    app.handle_key(key(KeyCode::Char('y')));
    assert!(app.modal.is_none());
    assert!(app.status.contains("approved"));

    app.modal = Some(Modal::Approval(ApprovalModal::new(
        2,
        "shell",
        "shell",
        json!({"command": "rm -rf /tmp/x"}),
    )));
    app.handle_key(key(KeyCode::Esc));
    assert!(app.modal.is_none());
    assert!(app.status.contains("denied"));
}

#[test]
fn scroll_keys_work_on_text_pages_and_transcripts() {
    let mut app = app();
    app.page = Page::Config;
    app.handle_key(key(KeyCode::Down));
    assert_eq!(app.data.config.scroll, 1);
    app.handle_key(key(KeyCode::PageDown));
    assert_eq!(app.data.config.scroll, 9);
    app.handle_key(key(KeyCode::Home));
    assert_eq!(app.data.config.scroll, 0);
    app.handle_key(key(KeyCode::End));
    assert_eq!(app.data.config.scroll, u16::MAX);

    app.page = Page::Agent;
    app.data.agent.tab = 0;
    app.handle_key(key(KeyCode::Up));
    assert_eq!(app.data.agent.scroll, 1);
    app.handle_key(key(KeyCode::End));
    assert_eq!(app.data.agent.scroll, 0);
    app.handle_key(key(KeyCode::Home));
    assert_eq!(app.data.agent.scroll, u16::MAX);
}

#[test]
fn agent_options_form_updates_local_options() {
    let mut app = app();
    app.open_form(FormKind::AgentOptions);
    if let Some(Modal::Form(form)) = &mut app.modal {
        for field in &mut form.fields {
            match field.key {
                "session" => field.value = FieldValue::Text("demo".to_string()),
                "read_only" => field.value = FieldValue::Bool(true),
                _ => {}
            }
        }
    }
    app.handle_key(key(KeyCode::Enter));
    assert!(app.modal.is_none());
    assert_eq!(app.data.agent.options.session, "demo");
    assert!(app.data.agent.options.read_only);
    assert!(app.status.contains("Agent options updated"));
}

fn wait_for_backend(app: &mut App) {
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
    loop {
        app.poll_backend();
        if !app.busy {
            break;
        }
        assert!(
            std::time::Instant::now() < deadline,
            "backend response timed out"
        );
        std::thread::sleep(std::time::Duration::from_millis(1));
    }
}

#[test]
#[ignore = "manual performance benchmark"]
fn bench_render_throughput() {
    use std::time::Instant;

    let backend = BackendHandle::spawn().expect("spawn backend");
    let mut app = App::new(backend);
    wait_for_backend(&mut app);
    for page in Page::ALL {
        if page != Page::Agent && page != Page::Console {
            app.page = page;
            app.refresh(page);
            wait_for_backend(&mut app);
        }
    }
    app.page = Page::Dashboard;

    let backend = TestBackend::new(160, 45);
    let mut terminal = Terminal::new(backend).expect("test terminal");
    for _ in 0..200 {
        terminal
            .draw(|frame| crate::ui::draw(frame, &mut app))
            .expect("warmup draw");
    }

    let same_frames = 5_000;
    let start = Instant::now();
    for _ in 0..same_frames {
        terminal
            .draw(|frame| crate::ui::draw(frame, &mut app))
            .expect("same page draw");
    }
    let same_elapsed = start.elapsed();

    let changed_frames = 3_000;
    let start = Instant::now();
    for index in 0..changed_frames {
        app.page = Page::ALL[index % Page::ALL.len()];
        terminal
            .draw(|frame| crate::ui::draw(frame, &mut app))
            .expect("changed page draw");
    }
    let changed_elapsed = start.elapsed();

    println!(
        "RUST_RENDER same_page n={same_frames} total_ms={:.1} us_per_frame={:.1} fps={:.0}",
        same_elapsed.as_secs_f64() * 1000.0,
        same_elapsed.as_secs_f64() * 1e6 / same_frames as f64,
        same_frames as f64 / same_elapsed.as_secs_f64()
    );
    println!(
        "RUST_RENDER changed_page n={changed_frames} total_ms={:.1} us_per_frame={:.1} fps={:.0}",
        changed_elapsed.as_secs_f64() * 1000.0,
        changed_elapsed.as_secs_f64() * 1e6 / changed_frames as f64,
        changed_frames as f64 / changed_elapsed.as_secs_f64()
    );
}
