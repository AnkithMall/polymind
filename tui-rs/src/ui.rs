mod pages;

use ratatui::layout::{Alignment, Constraint, Direction, Layout, Rect};
use ratatui::style::{Color, Modifier, Style};
use ratatui::text::{Line, Span, Text};
use ratatui::widgets::{
    Block, BorderType, Clear, List, ListItem, ListState, Paragraph, Row, Table, TableState, Tabs,
    Wrap,
};
use ratatui::Frame;

use crate::app::{App, StatusKind};
use crate::modal::{FormModal, Modal};
use crate::types::Page;

const ACCENT: Color = Color::Cyan;
const MUTED: Color = Color::DarkGray;
const OK: Color = Color::Green;
const DANGER: Color = Color::Red;
const WARN: Color = Color::Yellow;

pub fn draw(frame: &mut Frame, app: &mut App) {
    let area = frame.area();
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length(3),
            Constraint::Min(3),
            Constraint::Length(1),
        ])
        .split(area);

    draw_header(frame, chunks[0], app);
    let main = Layout::default()
        .direction(Direction::Horizontal)
        .constraints([Constraint::Length(22), Constraint::Min(20)])
        .split(chunks[1]);
    draw_sidebar(frame, main[0], app);
    draw_content(frame, main[1], app);
    draw_status(frame, chunks[2], app);

    if let Some(modal) = &mut app.modal {
        draw_modal(frame, area, modal, app.frame);
    }
}

fn draw_header(frame: &mut Frame, area: Rect, app: &App) {
    let title = Line::from(vec![
        Span::styled(
            " POLYMIND ",
            Style::default()
                .fg(Color::Black)
                .bg(ACCENT)
                .add_modifier(Modifier::BOLD),
        ),
        Span::raw("  "),
        Span::styled(
            app.page.title(),
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        ),
        Span::styled(
            format!("   {}", app.page.subtitle()),
            Style::default().fg(MUTED),
        ),
    ]);
    let hint = Line::from(vec![
        Span::styled(" Tabs ", Style::default().fg(MUTED)),
        Span::styled("←/→", Style::default().fg(ACCENT)),
        Span::styled(" · Pages ", Style::default().fg(MUTED)),
        Span::styled("Tab", Style::default().fg(ACCENT)),
        Span::styled(" · Actions ", Style::default().fg(MUTED)),
        Span::styled("Enter", Style::default().fg(ACCENT)),
        Span::styled(" · Help ", Style::default().fg(MUTED)),
        Span::styled("?", Style::default().fg(ACCENT)),
    ]);
    let paragraph = Paragraph::new(Text::from(vec![title, hint])).block(
        Block::default()
            .borders(ratatui::widgets::Borders::BOTTOM)
            .border_style(Style::default().fg(MUTED)),
    );
    frame.render_widget(paragraph, area);
}

fn draw_sidebar(frame: &mut Frame, area: Rect, app: &App) {
    let items = Page::ALL
        .iter()
        .map(|page| {
            let marker = if *page == app.page { "▸" } else { " " };
            ListItem::new(Line::from(vec![
                Span::styled(
                    format!("{marker} "),
                    Style::default().fg(if *page == app.page { ACCENT } else { MUTED }),
                ),
                Span::styled(format!("{:<2}", page.hotkey()), Style::default().fg(WARN)),
                Span::raw(" "),
                Span::raw(page.title()),
            ]))
        })
        .collect::<Vec<_>>();
    let mut state = ListState::default();
    state.select(Some(app.page.index()));
    let list = List::new(items)
        .block(
            Block::default()
                .title(" Pages ")
                .borders(ratatui::widgets::Borders::ALL)
                .border_type(BorderType::Rounded)
                .border_style(Style::default().fg(MUTED)),
        )
        .highlight_style(
            Style::default()
                .bg(Color::Indexed(236))
                .add_modifier(Modifier::BOLD),
        );
    frame.render_stateful_widget(list, area, &mut state);
}

fn draw_content(frame: &mut Frame, area: Rect, app: &mut App) {
    if app.page.has_tabs() {
        let chunks = Layout::default()
            .direction(Direction::Vertical)
            .constraints([Constraint::Length(2), Constraint::Min(3)])
            .split(area);
        let titles = app.page.tabs().iter().map(|title| Line::from(*title));
        let tabs = Tabs::new(titles)
            .select(app.current_tab())
            .highlight_style(
                Style::default()
                    .fg(ACCENT)
                    .add_modifier(Modifier::BOLD | Modifier::UNDERLINED),
            )
            .divider(Span::styled(" · ", Style::default().fg(MUTED)));
        frame.render_widget(tabs, chunks[0]);
        pages::draw_page(frame, chunks[1], app);
    } else {
        pages::draw_page(frame, area, app);
    }
}

fn draw_status(frame: &mut Frame, area: Rect, app: &App) {
    let spinner = if app.busy {
        ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"][(app.frame / 4) as usize % 10]
    } else {
        "·"
    };
    let color = match app.status_kind {
        StatusKind::Info => Color::Gray,
        StatusKind::Success => OK,
        StatusKind::Error => DANGER,
    };
    let line = Line::from(vec![
        Span::styled(
            format!(" {spinner} "),
            Style::default().fg(if app.busy { ACCENT } else { MUTED }),
        ),
        Span::styled(app.status.clone(), Style::default().fg(color)),
        Span::styled(
            "   ·  ? help  ·  r refresh  ·  ←/→ tabs  ·  q quit",
            Style::default().fg(MUTED),
        ),
    ]);
    frame.render_widget(
        Paragraph::new(line).style(Style::default().bg(Color::Indexed(235))),
        area,
    );
}

fn draw_modal(frame: &mut Frame, area: Rect, modal: &mut Modal, tick: u64) {
    match modal {
        Modal::Help => draw_help(frame, area),
        Modal::Detail(detail) => {
            let popup = centered(area, 88, 84);
            frame.render_widget(Clear, popup);
            let text: Vec<Line> = detail
                .text
                .lines()
                .map(|line| Line::from(line.to_string()))
                .collect();
            let paragraph = Paragraph::new(Text::from(text))
                .block(modal_block(&detail.title, ACCENT))
                .wrap(Wrap { trim: false })
                .scroll((detail.scroll, 0));
            frame.render_widget(paragraph, popup);
            let hint = Rect {
                x: popup.x,
                y: popup.y + popup.height.saturating_sub(1),
                width: popup.width,
                height: 1,
            };
            frame.render_widget(
                Paragraph::new(Line::from(vec![Span::styled(
                    " ↑/↓ scroll  ·  Esc close ",
                    Style::default().fg(MUTED),
                )]))
                .alignment(Alignment::Right),
                hint,
            );
        }
        Modal::Confirm(confirm) => {
            let popup = centered(area, 64, 24);
            frame.render_widget(Clear, popup);
            let color = if confirm.danger { DANGER } else { ACCENT };
            let chunks = Layout::default()
                .direction(Direction::Vertical)
                .constraints([
                    Constraint::Min(2),
                    Constraint::Length(1),
                    Constraint::Length(2),
                ])
                .split(popup);
            let block = modal_block(&confirm.title, color);
            let inner = block.inner(popup);
            frame.render_widget(block, popup);
            frame.render_widget(
                Paragraph::new(confirm.message.clone())
                    .wrap(Wrap { trim: false })
                    .style(Style::default().fg(Color::White)),
                inner,
            );
            let hint = Rect {
                x: chunks[2].x + 1,
                y: chunks[2].y,
                width: chunks[2].width.saturating_sub(2),
                height: 1,
            };
            frame.render_widget(
                Paragraph::new(Line::from(vec![
                    Span::styled("Enter / y", Style::default().fg(color)),
                    Span::styled(" confirm  ·  ", Style::default().fg(MUTED)),
                    Span::styled("Esc / n", Style::default().fg(MUTED)),
                    Span::styled(" cancel", Style::default().fg(MUTED)),
                ]))
                .alignment(Alignment::Center),
                hint,
            );
        }
        Modal::Approval(approval) => draw_approval(frame, area, approval),
        Modal::Form(form) => draw_form(frame, area, form, tick),
    }
}

fn draw_approval(frame: &mut Frame, area: Rect, approval: &crate::modal::ApprovalModal) {
    let popup = centered(area, 82, 72);
    frame.render_widget(Clear, popup);
    let block = modal_block("Tool approval required", WARN);
    let inner = block.inner(popup);
    frame.render_widget(block, popup);
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length(2),
            Constraint::Min(3),
            Constraint::Length(1),
        ])
        .split(inner);

    let header = Line::from(vec![
        Span::styled(
            &approval.tool,
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        ),
        Span::raw(" requests "),
        Span::styled(
            &approval.permission,
            Style::default().fg(WARN).add_modifier(Modifier::BOLD),
        ),
        Span::raw(" permission."),
    ]);
    frame.render_widget(Paragraph::new(header).wrap(Wrap { trim: false }), chunks[0]);

    let details =
        serde_json::to_string_pretty(&approval.args).unwrap_or_else(|_| approval.args.to_string());
    frame.render_widget(
        Paragraph::new(details)
            .wrap(Wrap { trim: false })
            .scroll((approval.scroll, 0))
            .style(Style::default().fg(Color::Gray)),
        chunks[1],
    );

    let hint = Line::from(vec![
        Span::styled("y / Enter", Style::default().fg(ACCENT)),
        Span::styled(" allow once  ·  ", Style::default().fg(MUTED)),
        Span::styled("a", Style::default().fg(WARN)),
        Span::styled(" always allow  ·  ", Style::default().fg(MUTED)),
        Span::styled("n / Esc", Style::default().fg(DANGER)),
        Span::styled(" deny  ·  ↑/↓ scroll", Style::default().fg(MUTED)),
    ]);
    frame.render_widget(Paragraph::new(hint), chunks[2]);
}

fn draw_form(frame: &mut Frame, area: Rect, form: &mut FormModal, tick: u64) {
    let height = (form.fields.len() as u16 + 6).min(area.height.saturating_sub(2));
    let width = area.width.saturating_sub(8).min(96);
    let popup = Rect {
        x: area.x + (area.width.saturating_sub(width)) / 2,
        y: area.y + (area.height.saturating_sub(height)) / 2,
        width,
        height,
    };
    frame.render_widget(Clear, popup);
    let block = modal_block(&form.title, ACCENT);
    let inner = block.inner(popup);
    frame.render_widget(block, popup);
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Min(2),
            Constraint::Length(1),
            Constraint::Length(1),
        ])
        .split(inner);

    let items = form
        .fields
        .iter()
        .enumerate()
        .map(|(index, field)| {
            let focused = index == form.focus;
            let label = if focused {
                format!("▸ {}:", field.label)
            } else {
                format!("  {}:", field.label)
            };
            let value_style = if focused {
                Style::default().fg(ACCENT).add_modifier(Modifier::BOLD)
            } else {
                Style::default().fg(Color::White)
            };
            let value = field.display(focused);
            let value = if value.is_empty() {
                Span::styled("(blank)", Style::default().fg(MUTED))
            } else {
                Span::styled(value, value_style)
            };
            ListItem::new(Line::from(vec![
                Span::styled(
                    label,
                    Style::default().fg(if focused { Color::White } else { Color::Gray }),
                ),
                Span::raw(" "),
                value,
            ]))
        })
        .collect::<Vec<_>>();
    let list = List::new(items).highlight_style(Style::default().bg(Color::Indexed(236)));
    frame.render_stateful_widget(list, chunks[0], &mut form.list_state);

    let spinner = if tick % 8 < 4 { "▸" } else { "▹" };
    frame.render_widget(
        Paragraph::new(Line::from(format!(
            " {spinner} Tab move · ←/→ change · Space toggle · Ctrl+S submit · Esc cancel"
        )))
        .style(Style::default().fg(MUTED)),
        chunks[1],
    );
    let message = form
        .error
        .as_deref()
        .unwrap_or("Ctrl+S or Enter submits the form.");
    let color = if form.error.is_some() { DANGER } else { MUTED };
    frame.render_widget(
        Paragraph::new(Line::from(message.to_string())).style(Style::default().fg(color)),
        chunks[2],
    );
}

fn draw_help(frame: &mut Frame, area: Rect) {
    let popup = centered(area, 86, 82);
    frame.render_widget(Clear, popup);
    let block = modal_block("Help & keybindings", ACCENT);
    let inner = block.inner(popup);
    frame.render_widget(block, popup);
    let sections = [
        (
            "Global",
            "1-9,0 pages · D diagnostics · C console · Tab/Shift+Tab cycle pages · ←/→ tabs",
        ),
        (
            "",
            "Enter act/detail · r refresh · ? or F1 help · q quit · Esc dismiss",
        ),
        (
            "Models",
            "s search · w download · x delete · a scan · A scan directory · l scan all · m migrate",
        ),
        ("Hardware", "f scan · v validate"),
        ("Runtime", "o optimize · v validate selected · i chat"),
        ("Pipelines", "u run · k quick run · g suggestions"),
        ("Confidence", "c compute · x reset · d domain detail"),
        (
            "Library",
            "Domains: n create · e edit · x delete · o export · i import",
        ),
        (
            "",
            "Suites: n create · e edit · x delete · a add · u edit question · t remove question",
        ),
        ("", "Categories: n add · e edit · x delete · c clone"),
        (
            "Config",
            "g get · s set · l logging value · p pipeline value",
        ),
        (
            "Skills",
            "Tools: t test · i install · Space enable/disable · MCP: n add · t tools · x remove",
        ),
        ("Agent", "i ask · o options · x clear conversation"),
        ("Diagnostics", "s seed demo · x reset demo · Enter detail"),
        ("Console", "i or Enter run a command"),
        (
            "Note",
            "Sensitive tools and writes outside the agent working dir require approval; read-only mode blocks writes.",
        ),
    ];
    let lines = sections
        .iter()
        .map(|(title, body)| {
            Line::from(vec![
                Span::styled(
                    format!("{title:<12}"),
                    Style::default().fg(ACCENT).add_modifier(Modifier::BOLD),
                ),
                Span::styled(body.to_string(), Style::default().fg(Color::Gray)),
            ])
        })
        .collect::<Vec<_>>();
    frame.render_widget(
        Paragraph::new(Text::from(lines))
            .wrap(Wrap { trim: false })
            .block(Block::default()),
        inner,
    );
}

fn modal_block(title: &str, color: Color) -> Block<'static> {
    Block::default()
        .title(format!(" {title} "))
        .title_style(Style::default().fg(color).add_modifier(Modifier::BOLD))
        .borders(ratatui::widgets::Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(color))
        .style(Style::default().bg(Color::Indexed(234)))
}

fn centered(area: Rect, percent_x: u16, percent_y: u16) -> Rect {
    let width = area.width * percent_x / 100;
    let height = area.height * percent_y / 100;
    Rect {
        x: area.x + (area.width.saturating_sub(width)) / 2,
        y: area.y + (area.height.saturating_sub(height)) / 2,
        width,
        height,
    }
}

// ── Shared page helpers ─────────────────────────────────────

pub(super) fn panel_block(title: &str) -> Block<'static> {
    Block::default()
        .title(format!(" {title} "))
        .title_style(Style::default().fg(ACCENT))
        .borders(ratatui::widgets::Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(MUTED))
}

pub(super) fn render_table(
    frame: &mut Frame,
    area: Rect,
    title: &str,
    headers: &[&str],
    rows: Vec<Row<'static>>,
    widths: &[Constraint],
    state: &mut TableState,
) {
    let header = Row::new(headers.iter().map(|header| header.to_string()))
        .style(Style::default().fg(ACCENT).add_modifier(Modifier::BOLD))
        .bottom_margin(1);
    let table = Table::new(rows, widths.to_vec())
        .header(header)
        .block(panel_block(title))
        .row_highlight_style(
            Style::default()
                .bg(Color::Indexed(237))
                .add_modifier(Modifier::BOLD),
        )
        .highlight_symbol("▸ ");
    frame.render_stateful_widget(table, area, state);
}

pub(super) fn render_text(frame: &mut Frame, area: Rect, title: &str, text: &str, scroll: u16) {
    let paragraph = Paragraph::new(text.to_string())
        .block(panel_block(title))
        .wrap(Wrap { trim: false })
        .scroll((scroll, 0))
        .style(Style::default().fg(Color::Gray));
    frame.render_widget(paragraph, area);
}

pub(super) fn render_log(frame: &mut Frame, area: Rect, title: &str, log: &[String]) {
    let inner_height = area.height.saturating_sub(2) as usize;
    let scroll = log.len().saturating_sub(inner_height) as u16;
    let lines = if log.is_empty() {
        vec![Line::from(Span::styled(
            "No activity yet. Press ? for available actions.",
            Style::default().fg(MUTED),
        ))]
    } else {
        log.iter()
            .map(|line| Line::from(line.to_string()))
            .collect::<Vec<_>>()
    };
    let paragraph = Paragraph::new(Text::from(lines))
        .block(panel_block(title))
        .scroll((scroll, 0))
        .style(Style::default().fg(Color::Gray));
    frame.render_widget(paragraph, area);
}

pub(super) fn split_log(area: Rect) -> std::rc::Rc<[Rect]> {
    Layout::default()
        .direction(Direction::Vertical)
        .constraints([Constraint::Min(6), Constraint::Length(8)])
        .split(area)
}

pub(super) fn hint(frame: &mut Frame, area: Rect, text: &str) {
    frame.render_widget(
        Paragraph::new(text.to_string()).style(Style::default().fg(MUTED)),
        area,
    );
}

pub(super) fn transcript_lines(entries: &[crate::state::TranscriptEntry]) -> Vec<Line<'static>> {
    if entries.is_empty() {
        return vec![Line::from(Span::styled(
            "No messages yet. Press i to start.",
            Style::default().fg(MUTED),
        ))];
    }
    entries
        .iter()
        .flat_map(|entry| {
            let (label, color) = match entry.role {
                "user" => ("you ›", Color::Cyan),
                "assistant" => ("model ›", Color::Green),
                _ => ("error ›", Color::Red),
            };
            let mut lines = vec![Line::from(Span::styled(
                label.to_string(),
                Style::default().fg(color).add_modifier(Modifier::BOLD),
            ))];
            lines.extend(
                entry
                    .content
                    .lines()
                    .map(|line| Line::from(format!("  {line}"))),
            );
            lines.push(Line::raw(""));
            lines
        })
        .collect()
}

pub(super) fn styled_kv(key: &str, value: impl Into<String>) -> Line<'static> {
    Line::from(vec![
        Span::styled(format!("{key:<22}"), Style::default().fg(MUTED)),
        Span::styled(value.into(), Style::default().fg(Color::White)),
    ])
}
