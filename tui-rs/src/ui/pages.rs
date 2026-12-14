use ratatui::layout::{Constraint, Direction, Layout, Rect};
use ratatui::style::{Modifier, Style};
use ratatui::text::{Line, Span, Text};
use ratatui::widgets::{Paragraph, Row, Wrap};
use ratatui::Frame;

use super::{
    hint, panel_block, render_log, render_table, render_text, split_log, styled_kv,
    transcript_lines, ACCENT, DANGER, MUTED, OK,
};
use crate::app::App;
use crate::state::TranscriptEntry;
use crate::types::Page;

pub fn draw_page(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.page {
        Page::Dashboard => dashboard(frame, area, app),
        Page::Models => models(frame, area, app),
        Page::Hardware => hardware(frame, area, app),
        Page::Runtime => runtime(frame, area, app),
        Page::Pipelines => pipelines(frame, area, app),
        Page::Confidence => confidence(frame, area, app),
        Page::Library => library(frame, area, app),
        Page::Config => config(frame, area, app),
        Page::Skills => skills(frame, area, app),
        Page::Agent => agent(frame, area, app),
        Page::Diagnostics => diagnostics(frame, area, app),
        Page::Console => console(frame, area, app),
    }
}

fn row(cells: Vec<String>) -> Row<'static> {
    Row::new(cells)
}

fn dashboard(frame: &mut Frame, area: Rect, app: &mut App) {
    let chunks = Layout::default()
        .direction(Direction::Horizontal)
        .constraints([Constraint::Percentage(42), Constraint::Percentage(58)])
        .split(area);
    let mut lines = Vec::new();
    if let Some(summary) = &app.data.dashboard.summary {
        lines.push(styled_kv("Models", summary.models.to_string()));
        lines.push(styled_kv("Hardware profile", summary.hardware.clone()));
        lines.push(styled_kv("GPUs", summary.gpus.to_string()));
        lines.push(styled_kv("Runtime profiles", summary.runtime.to_string()));
        lines.push(styled_kv(
            "Confidence scores",
            summary.confidence.to_string(),
        ));
        lines.push(styled_kv("Domains", summary.domains.to_string()));
        lines.push(styled_kv("Skills", summary.skills.to_string()));
        lines.push(Line::raw(""));
        lines.push(Line::from(vec![
            Span::styled("Pipeline ready      ", Style::default().fg(MUTED)),
            if summary.pipeline_ready {
                Span::styled("yes", Style::default().fg(OK))
            } else {
                Span::styled("no", Style::default().fg(DANGER))
            },
        ]));
        lines.push(Line::raw(""));
        lines.push(Line::from(Span::styled(
            "Next steps",
            Style::default().fg(ACCENT).add_modifier(Modifier::BOLD),
        )));
        if summary.models == 0 {
            lines.push(Line::from(
                "  • Download a model from the Models screen (press 2).",
            ));
        }
        if summary.hardware == "not created" {
            lines.push(Line::from(
                "  • Scan hardware from the Hardware screen (press 3).",
            ));
        }
        if summary.runtime == 0 {
            lines.push(Line::from(
                "  • Optimize a runtime profile (press 4, then o).",
            ));
        }
        if summary.pipeline_ready {
            lines.push(Line::from(
                "  • Run a pipeline from the Pipelines screen (press 5).",
            ));
        }
        lines.push(Line::raw(""));
        lines.push(Line::from(Span::styled(
            "Dashboard loads summary and doctor checks in one batch.",
            Style::default().fg(MUTED),
        )));
    } else {
        lines.push(Line::from(Span::styled(
            "Loading summary…",
            Style::default().fg(MUTED),
        )));
    }
    frame.render_widget(
        Paragraph::new(Text::from(lines))
            .block(panel_block("Overview"))
            .wrap(Wrap { trim: false }),
        chunks[0],
    );

    let rows = app
        .data
        .dashboard
        .checks
        .iter()
        .map(|check| {
            row(vec![
                check.name.clone(),
                if check.ok { "ok" } else { "failed" }.to_string(),
                check.detail.clone(),
            ])
        })
        .collect();
    render_table(
        frame,
        chunks[1],
        "Doctor checks",
        &["Check", "Status", "Detail"],
        rows,
        &[
            Constraint::Length(28),
            Constraint::Length(8),
            Constraint::Min(10),
        ],
        &mut app.data.dashboard.doctor_state,
    );
}

fn models(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.models.tab {
        0 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .models
                .installed
                .iter()
                .map(|model| {
                    row(vec![
                        model.id.clone(),
                        model.filename.clone(),
                        model.size.clone(),
                        model.quantization.clone(),
                        model.status.clone(),
                        model.path.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Installed models",
                &["ID", "Filename", "Size", "Quant", "Status", "Path"],
                rows,
                &[
                    Constraint::Length(16),
                    Constraint::Length(30),
                    Constraint::Length(9),
                    Constraint::Length(9),
                    Constraint::Length(10),
                    Constraint::Min(12),
                ],
                &mut app.data.models.installed_state,
            );
            render_log(frame, chunks[1], "Models activity", &app.data.models.log);
        }
        1 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .models
                .search
                .iter()
                .map(|item| {
                    row(vec![
                        item.repo_id.clone(),
                        item.filename.clone(),
                        item.size.clone(),
                        item.quantization.clone(),
                        item.compatibility.clone(),
                        if item.downloaded { "yes" } else { "" }.to_string(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Search results · press s to search, w to download",
                &[
                    "Repository",
                    "Filename",
                    "Size",
                    "Quant",
                    "Compatibility",
                    "Have",
                ],
                rows,
                &[
                    Constraint::Length(32),
                    Constraint::Length(34),
                    Constraint::Length(9),
                    Constraint::Length(9),
                    Constraint::Length(14),
                    Constraint::Length(5),
                ],
                &mut app.data.models.search_state,
            );
            render_log(frame, chunks[1], "Search activity", &app.data.models.log);
        }
        _ => render_log(
            frame,
            area,
            "Maintenance · a scan registry · A scan directory · l scan all · m migrate",
            &app.data.models.log,
        ),
    }
}

fn hardware(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.hardware.tab {
        0 => render_text(
            frame,
            area,
            "Hardware summary · f scan · v validate · ↑/↓ scroll",
            &app.data.hardware.summary,
            app.data.hardware.scroll,
        ),
        _ => render_log(
            frame,
            area,
            "Hardware validation · f rescan · v validate",
            &app.data.hardware.log,
        ),
    }
}

fn runtime(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.runtime.tab {
        0 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .runtime
                .profiles
                .iter()
                .map(|item| {
                    row(vec![
                        item.model_id.clone(),
                        item.filename.clone(),
                        item.status.clone(),
                        item.backend.clone(),
                        item.gpu_layers.clone(),
                        item.context.clone(),
                        item.threads.clone(),
                        item.speed.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Runtime profiles · Enter detail · v validate · i chat",
                &[
                    "Model", "Filename", "Status", "Backend", "GPU", "Context", "Threads", "Speed",
                ],
                rows,
                &[
                    Constraint::Length(16),
                    Constraint::Length(28),
                    Constraint::Length(10),
                    Constraint::Length(10),
                    Constraint::Length(5),
                    Constraint::Length(8),
                    Constraint::Length(7),
                    Constraint::Length(12),
                ],
                &mut app.data.runtime.table_state,
            );
            render_log(frame, chunks[1], "Runtime activity", &app.data.runtime.log);
        }
        1 => render_log(
            frame,
            area,
            "Optimization · o optimize · r refresh",
            &app.data.runtime.log,
        ),
        _ => render_transcript(
            frame,
            area,
            "Chat · ↑/↓ scroll",
            &app.data.runtime.chat,
            app.data.runtime.chat_scroll,
        ),
    }
}

fn pipelines(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.pipelines.tab {
        0 => {
            let chunks = Layout::default()
                .direction(Direction::Vertical)
                .constraints([Constraint::Length(3), Constraint::Min(4)])
                .split(area);
            hint(
                frame,
                chunks[0],
                " u run pipeline · k quick run · g suggestions. Role overrides live in the run form. ",
            );
            render_log(frame, chunks[1], "Pipeline output", &app.data.pipelines.log);
        }
        1 => render_text(
            frame,
            area,
            "Pipeline status · r refresh · ↑/↓ scroll",
            &app.data.pipelines.status,
            app.data.pipelines.scroll,
        ),
        _ => render_text(
            frame,
            area,
            "Model suggestions · g refresh · ↑/↓ scroll",
            &app.data.pipelines.suggestions,
            app.data.pipelines.scroll,
        ),
    }
}

fn confidence(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.confidence.tab {
        0 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .confidence
                .rows
                .iter()
                .map(|item| {
                    row(vec![
                        item.model_id.clone(),
                        item.domain.clone(),
                        item.score.clone(),
                        item.suites.to_string(),
                        item.questions.to_string(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Capability scores · Enter detail · c compute · x reset",
                &["Model", "Domain", "Score", "Suites", "Questions"],
                rows,
                &[
                    Constraint::Length(24),
                    Constraint::Length(22),
                    Constraint::Length(10),
                    Constraint::Length(8),
                    Constraint::Length(10),
                ],
                &mut app.data.confidence.table_state,
            );
            render_log(
                frame,
                chunks[1],
                "Confidence activity",
                &app.data.confidence.log,
            );
        }
        1 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .confidence
                .domains
                .iter()
                .map(|domain| {
                    row(vec![
                        domain.id.clone(),
                        domain.name.clone(),
                        domain.kind.clone(),
                        domain.suites.to_string(),
                        domain.questions.to_string(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Domains · Enter detail",
                &["ID", "Name", "Type", "Suites", "Questions"],
                rows,
                &[
                    Constraint::Length(22),
                    Constraint::Length(30),
                    Constraint::Length(12),
                    Constraint::Length(8),
                    Constraint::Length(10),
                ],
                &mut app.data.confidence.domain_state,
            );
            render_log(
                frame,
                chunks[1],
                "Confidence activity",
                &app.data.confidence.log,
            );
        }
        _ => render_log(
            frame,
            area,
            "Compute · c compute confidence · r refresh",
            &app.data.confidence.log,
        ),
    }
}

fn library(frame: &mut Frame, area: Rect, app: &mut App) {
    let chunks = split_log(area);
    match app.data.library.tab {
        0 | 2 => {
            let rows = app
                .data
                .library
                .domains
                .iter()
                .map(|domain| {
                    row(vec![
                        domain.id.clone(),
                        domain.name.clone(),
                        domain.kind.clone(),
                        domain.suites.to_string(),
                        domain.questions.to_string(),
                        domain.aliases.clone(),
                    ])
                })
                .collect();
            let title = if app.data.library.tab == 0 {
                "Domains & categories · n create · e edit · x delete · o export · i import"
            } else {
                "Categories · n add · e edit · x delete · c clone"
            };
            let state = if app.data.library.tab == 0 {
                &mut app.data.library.domain_state
            } else {
                &mut app.data.library.category_state
            };
            render_table(
                frame,
                chunks[0],
                title,
                &["ID", "Name", "Type", "Suites", "Questions", "Aliases"],
                rows,
                &[
                    Constraint::Length(20),
                    Constraint::Length(26),
                    Constraint::Length(10),
                    Constraint::Length(8),
                    Constraint::Length(10),
                    Constraint::Min(10),
                ],
                state,
            );
        }
        _ => {
            let rows = app
                .data
                .library
                .suites
                .iter()
                .map(|suite| {
                    row(vec![
                        suite.domain_id.clone(),
                        suite.suite_id.clone(),
                        suite.name.clone(),
                        suite.difficulty.clone(),
                        suite.questions.to_string(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Suites · n create · e edit · x delete · a add question · u edit · t remove",
                &["Domain", "Suite ID", "Name", "Difficulty", "Questions"],
                rows,
                &[
                    Constraint::Length(20),
                    Constraint::Length(18),
                    Constraint::Length(30),
                    Constraint::Length(10),
                    Constraint::Length(10),
                ],
                &mut app.data.library.suite_state,
            );
        }
    }
    render_log(frame, chunks[1], "Library activity", &app.data.library.log);
}

fn config(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.config.tab {
        0 => render_text(
            frame,
            area,
            "Configuration overview · r refresh · ↑/↓ scroll",
            &app.data.config.overview,
            app.data.config.scroll,
        ),
        1 => {
            let text = if app.data.config.get_output.is_empty() {
                "Use g to read a key or s to set one. The last result appears here and in a detail modal."
            } else {
                &app.data.config.get_output
            };
            render_text(
                frame,
                area,
                "Get & Set · g get · s set · ↑/↓ scroll",
                text,
                app.data.config.scroll,
            );
        }
        2 => render_text(
            frame,
            area,
            "Logging · l set value · ↑/↓ scroll",
            &app.data.config.logging,
            app.data.config.scroll,
        ),
        _ => render_text(
            frame,
            area,
            "Pipeline settings · p set value · ↑/↓ scroll",
            &app.data.config.pipeline,
            app.data.config.scroll,
        ),
    }
}

fn skills(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.skills.tab {
        0 => {
            let chunks = split_log(area);
            let rows = app
                .data
                .skills
                .skills
                .iter()
                .map(|skill| {
                    row(vec![
                        skill.name.clone(),
                        skill.status.clone(),
                        skill.source.clone(),
                        skill.description.clone(),
                        skill.approval.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Tool skills · Enter detail · t test · i install · Space toggle",
                &["Name", "Status", "Source", "Description", "Approval"],
                rows,
                &[
                    Constraint::Length(22),
                    Constraint::Length(10),
                    Constraint::Length(12),
                    Constraint::Length(34),
                    Constraint::Length(12),
                ],
                &mut app.data.skills.skill_state,
            );
            render_log(frame, chunks[1], "Skills activity", &app.data.skills.log);
        }
        1 => {
            let chunks = Layout::default()
                .direction(Direction::Vertical)
                .constraints([
                    Constraint::Length(9),
                    Constraint::Min(5),
                    Constraint::Length(6),
                ])
                .split(area);
            render_text(
                frame,
                chunks[0],
                "SKILL.md status",
                &app.data.skills.status,
                0,
            );
            let rows = app
                .data
                .skills
                .agents
                .iter()
                .map(|skill| {
                    row(vec![
                        skill.name.clone(),
                        skill.status.clone(),
                        skill.description.clone(),
                        skill.permissions.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[1],
                "Agent-visible skills · t test · Enter detail",
                &["Name", "Status", "Description", "Permissions"],
                rows,
                &[
                    Constraint::Length(22),
                    Constraint::Length(10),
                    Constraint::Min(20),
                    Constraint::Length(18),
                ],
                &mut app.data.skills.agent_state,
            );
            render_log(frame, chunks[2], "Skills activity", &app.data.skills.log);
        }
        _ => {
            let chunks = split_log(area);
            let rows = app
                .data
                .skills
                .mcp
                .iter()
                .map(|server| {
                    row(vec![
                        server.name.clone(),
                        server.transport.clone(),
                        server.tools.clone(),
                        server.status.clone(),
                        server.target.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "MCP servers · n add · t tools · x remove · Space toggle",
                &["Name", "Transport", "Tools", "Status", "Target"],
                rows,
                &[
                    Constraint::Length(22),
                    Constraint::Length(12),
                    Constraint::Length(24),
                    Constraint::Length(10),
                    Constraint::Min(16),
                ],
                &mut app.data.skills.mcp_state,
            );
            render_log(frame, chunks[1], "MCP activity", &app.data.skills.log);
        }
    }
}

fn agent(frame: &mut Frame, area: Rect, app: &mut App) {
    match app.data.agent.tab {
        0 => {
            let chunks = Layout::default()
                .direction(Direction::Vertical)
                .constraints([Constraint::Min(5), Constraint::Length(2)])
                .split(area);
            render_transcript(
                frame,
                chunks[0],
                "Agent chat",
                &app.data.agent.transcript,
                app.data.agent.scroll,
            );
            hint(
                frame,
                chunks[1],
                " i ask · o options · x clear · tool calls are auto-approved; enable read-only mode to block writes. ",
            );
        }
        1 => render_text(
            frame,
            area,
            "Sessions · o edit options · ↑/↓ scroll",
            &format!(
                "{}\n\nSessions are persisted when a session name is set. Use Options to configure a session ID, model, tool mode, read-only mode, memory, or working directory.",
                app.data.agent.options.summary()
            ),
            app.data.agent.info_scroll,
        ),
        _ => render_text(
            frame,
            area,
            "Agent options · o edit · ↑/↓ scroll",
            &app.data.agent.options.summary(),
            app.data.agent.info_scroll,
        ),
    }
}

fn diagnostics(frame: &mut Frame, area: Rect, app: &mut App) {
    let chunks = split_log(area);
    match app.data.diagnostics.tab {
        0 => {
            let rows = app
                .data
                .diagnostics
                .checks
                .iter()
                .map(|check| {
                    row(vec![
                        check.name.clone(),
                        if check.ok { "ok" } else { "failed" }.to_string(),
                        check.detail.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Doctor checks · Enter detail · r refresh",
                &["Check", "Status", "Detail"],
                rows,
                &[
                    Constraint::Length(30),
                    Constraint::Length(8),
                    Constraint::Min(18),
                ],
                &mut app.data.diagnostics.check_state,
            );
        }
        1 => {
            let rows = app
                .data
                .diagnostics
                .demo
                .iter()
                .map(|item| {
                    row(vec![
                        item.domain.clone(),
                        item.status.clone(),
                        item.detail.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Demo readiness · s seed demo · x reset demo",
                &["Domain", "Status", "Detail"],
                rows,
                &[
                    Constraint::Length(26),
                    Constraint::Length(12),
                    Constraint::Min(20),
                ],
                &mut app.data.diagnostics.demo_state,
            );
        }
        _ => {
            let rows = app
                .data
                .diagnostics
                .capabilities
                .iter()
                .map(|item| {
                    row(vec![
                        item.model_id.clone(),
                        item.domain.clone(),
                        format!("{:.3}", item.score),
                        item.best_domain.clone(),
                    ])
                })
                .collect();
            render_table(
                frame,
                chunks[0],
                "Capability profiles · Enter detail · r refresh",
                &["Model", "Domain", "Score", "Best domain"],
                rows,
                &[
                    Constraint::Length(26),
                    Constraint::Length(24),
                    Constraint::Length(10),
                    Constraint::Length(24),
                ],
                &mut app.data.diagnostics.capability_state,
            );
        }
    }
    render_log(
        frame,
        chunks[1],
        "Diagnostics activity",
        &app.data.diagnostics.log,
    );
}

fn console(frame: &mut Frame, area: Rect, app: &mut App) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([Constraint::Min(4), Constraint::Length(2)])
        .split(area);
    let (text, scroll) = if app.data.console.lines.is_empty() {
        (
            "Command console\n\nPress i or Enter to run any non-interactive Polymind command.\nThe `polymind` prefix is optional.".to_string(),
            0,
        )
    } else {
        let lines = &app.data.console.lines;
        let inner_height = chunks[0].height.saturating_sub(2) as usize;
        let bottom = lines.len().saturating_sub(inner_height);
        let scroll = bottom.saturating_sub(app.data.console.scroll as usize) as u16;
        (lines.join("\n"), scroll)
    };
    render_text(frame, chunks[0], "Console output", &text, scroll);
    hint(
        frame,
        chunks[1],
        " i run command · ↑/↓ scroll output · commands run through the CoreBackend CLI runner. ",
    );
}

fn render_transcript(
    frame: &mut Frame,
    area: Rect,
    title: &str,
    entries: &[TranscriptEntry],
    offset: u16,
) {
    let lines = transcript_lines(entries);
    let inner_height = area.height.saturating_sub(2) as usize;
    let bottom = lines.len().saturating_sub(inner_height);
    let scroll = bottom.saturating_sub(offset as usize) as u16;
    let mut block = panel_block(title);
    block = block.border_style(Style::default().fg(MUTED));
    let paragraph = Paragraph::new(Text::from(lines))
        .block(block)
        .wrap(Wrap { trim: false })
        .scroll((scroll, 0));
    frame.render_widget(paragraph, area);
}
