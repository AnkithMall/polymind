mod app;
mod backend;
mod modal;
mod state;
mod types;
mod ui;

#[cfg(test)]
mod tests;

use std::time::Duration;

use anyhow::Result;
use crossterm::event::{self, Event, KeyEventKind};

use crate::backend::BackendHandle;

fn main() -> Result<()> {
    let backend = match BackendHandle::spawn() {
        Ok(backend) => backend,
        Err(error) => {
            eprintln!("{error}");
            eprintln!();
            eprintln!(
                "Set POLYMIND_BIN to the Polymind executable, or run from a checkout with `uv`."
            );
            std::process::exit(1);
        }
    };

    let mut terminal = ratatui::init();
    let mut app = app::App::new(backend);
    let result = run(&mut terminal, &mut app);
    ratatui::restore();
    result
}

fn run(terminal: &mut ratatui::DefaultTerminal, app: &mut app::App) -> Result<()> {
    while app.running {
        terminal.draw(|frame| ui::draw(frame, app))?;
        app.poll_backend();
        app.tick();

        let timeout = if app.busy {
            Duration::from_millis(80)
        } else {
            Duration::from_millis(250)
        };

        if event::poll(timeout)? {
            if let Event::Key(key) = event::read()? {
                if key.kind == KeyEventKind::Press {
                    app.handle_key(key);
                }
            }
        }
    }
    Ok(())
}
