use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};

use anyhow::{anyhow, Context, Result};
use serde::Deserialize;
use serde_json::{json, Value};

use crate::types::{ApprovalRequest, BackendEvent, Call, ItemResult};

#[derive(Debug, Clone)]
struct CommandSpec {
    program: String,
    args: Vec<String>,
    cwd: Option<PathBuf>,
}

#[derive(Debug)]
enum Job {
    Request { id: u64, calls: Vec<Call> },
    Shutdown,
}

pub struct BackendHandle {
    tx: Option<Sender<Job>>,
    rx: Receiver<BackendEvent>,
    worker: Option<JoinHandle<()>>,
    pid: Arc<AtomicU32>,
    stdin: Arc<Mutex<Option<ChildStdin>>>,
}

impl BackendHandle {
    pub fn spawn() -> Result<Self> {
        let spec = discover()?;
        let (job_tx, job_rx) = mpsc::channel();
        let (event_tx, event_rx) = mpsc::channel();
        let pid = Arc::new(AtomicU32::new(0));
        let worker_pid = Arc::clone(&pid);
        let stdin = Arc::new(Mutex::new(None));
        let worker_stdin = Arc::clone(&stdin);
        let worker = thread::Builder::new()
            .name("polymind-backend".to_string())
            .spawn(move || worker(spec, job_rx, event_tx, worker_pid, worker_stdin))
            .context("failed to start the backend worker")?;
        Ok(Self {
            tx: Some(job_tx),
            rx: event_rx,
            worker: Some(worker),
            pid,
            stdin,
        })
    }

    #[cfg(test)]
    pub fn dummy() -> Self {
        let (_event_tx, event_rx) = mpsc::channel();
        Self {
            tx: None,
            rx: event_rx,
            worker: None,
            pid: Arc::new(AtomicU32::new(0)),
            stdin: Arc::new(Mutex::new(None)),
        }
    }

    pub fn request(&self, id: u64, calls: Vec<Call>) -> Result<()> {
        let Some(tx) = &self.tx else {
            return Ok(());
        };
        tx.send(Job::Request { id, calls })
            .map_err(|_| anyhow!("The Polymind backend worker is not running."))
    }

    pub fn respond_approval(&self, id: u64, decision: &str) -> Result<()> {
        let mut guard = self
            .stdin
            .lock()
            .map_err(|_| anyhow!("The backend stdin lock is poisoned."))?;
        let Some(stdin) = guard.as_mut() else {
            return Ok(());
        };
        writeln!(stdin, "{}", json!({"id": id, "approval": decision}))?;
        stdin.flush()?;
        Ok(())
    }

    pub fn try_recv(&self) -> Option<BackendEvent> {
        self.rx.try_recv().ok()
    }
}

impl Drop for BackendHandle {
    fn drop(&mut self) {
        if let Some(tx) = self.tx.take() {
            let _ = tx.send(Job::Shutdown);
        }
        let pid = self.pid.load(Ordering::SeqCst);
        if pid != 0 {
            terminate(pid);
        }
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

fn discover() -> Result<CommandSpec> {
    if let Ok(spec) = std::env::var("POLYMIND_BIN") {
        let mut parts = spec.split_whitespace().filter(|part| !part.is_empty());
        let program = parts
            .next()
            .ok_or_else(|| anyhow!("POLYMIND_BIN is empty."))?
            .to_string();
        let mut args: Vec<String> = parts.map(ToString::to_string).collect();
        args.extend(["tui-api", "serve"].iter().map(ToString::to_string));
        return Ok(CommandSpec {
            program,
            args,
            cwd: None,
        });
    }

    if command_exists("polymind") && supports_tui_api("polymind", &[], None) {
        return Ok(CommandSpec {
            program: "polymind".to_string(),
            args: vec!["tui-api".to_string(), "serve".to_string()],
            cwd: None,
        });
    }

    if command_exists("uv") {
        if let Some(root) = find_project_root() {
            if supports_tui_api("uv", &["run", "polymind"], Some(&root)) {
                return Ok(CommandSpec {
                    program: "uv".to_string(),
                    args: vec![
                        "run".to_string(),
                        "polymind".to_string(),
                        "tui-api".to_string(),
                        "serve".to_string(),
                    ],
                    cwd: Some(root),
                });
            }
        }
    }

    Err(anyhow!(
        "Could not find a Polymind CLI with the `tui-api` bridge. Run from the repository root with `uv`, install a current Polymind release, or set POLYMIND_BIN."
    ))
}

fn command_exists(program: &str) -> bool {
    Command::new(program)
        .arg("--help")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|status| status.success())
        .unwrap_or(false)
}

fn supports_tui_api(program: &str, args: &[&str], cwd: Option<&Path>) -> bool {
    let mut command = Command::new(program);
    command
        .args(args)
        .args(["tui-api", "--help"])
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Some(cwd) = cwd {
        command.current_dir(cwd);
    }
    command
        .status()
        .map(|status| status.success())
        .unwrap_or(false)
}

fn find_project_root() -> Option<PathBuf> {
    let mut current = std::env::current_dir().ok()?;
    loop {
        if current.join("pyproject.toml").is_file() {
            return Some(current);
        }
        if !current.pop() {
            return None;
        }
    }
}

fn worker(
    spec: CommandSpec,
    jobs: Receiver<Job>,
    events: Sender<BackendEvent>,
    pid: Arc<AtomicU32>,
    stdin: Arc<Mutex<Option<ChildStdin>>>,
) {
    let mut process: Option<BackendProcess> = None;

    while let Ok(job) = jobs.recv() {
        match job {
            Job::Shutdown => break,
            Job::Request { id, calls } => {
                if process.is_none() {
                    match BackendProcess::spawn(&spec, Arc::clone(&pid), Arc::clone(&stdin)) {
                        Ok(spawned) => process = Some(spawned),
                        Err(error) => {
                            let _ = events.send(BackendEvent {
                                id,
                                items: Vec::new(),
                                error: Some(format!("{error:#}")),
                                ..Default::default()
                            });
                            continue;
                        }
                    }
                }

                let result = process
                    .as_mut()
                    .expect("backend process was just spawned")
                    .request(id, &calls, &events);
                match result {
                    Ok(event) => {
                        let _ = events.send(event);
                    }
                    Err(error) => {
                        if let Some(mut dead) = process.take() {
                            dead.kill();
                        }
                        let _ = events.send(BackendEvent {
                            id,
                            items: Vec::new(),
                            error: Some(format!("{error:#}")),
                            ..Default::default()
                        });
                    }
                }
            }
        }
    }

    if let Some(mut process) = process {
        process.kill();
    }
}

struct BackendProcess {
    child: Child,
    stdin: Arc<Mutex<Option<ChildStdin>>>,
    stdout: BufReader<ChildStdout>,
    pid: Arc<AtomicU32>,
}

impl BackendProcess {
    fn spawn(
        spec: &CommandSpec,
        pid: Arc<AtomicU32>,
        stdin: Arc<Mutex<Option<ChildStdin>>>,
    ) -> Result<Self> {
        let mut command = Command::new(&spec.program);
        command
            .args(&spec.args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .env("PYTHONUNBUFFERED", "1");
        if let Some(cwd) = &spec.cwd {
            command.current_dir(cwd);
        }

        let mut child = command
            .spawn()
            .with_context(|| format!("failed to start `{}`", spec.program))?;
        let child_stdin = child
            .stdin
            .take()
            .ok_or_else(|| anyhow!("backend stdin was not captured"))?;
        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| anyhow!("backend stdout was not captured"))?;
        *stdin
            .lock()
            .map_err(|_| anyhow!("backend stdin lock is poisoned"))? = Some(child_stdin);
        pid.store(child.id(), Ordering::SeqCst);

        Ok(Self {
            child,
            stdin,
            stdout: BufReader::new(stdout),
            pid,
        })
    }

    fn request(
        &mut self,
        id: u64,
        calls: &[Call],
        events: &Sender<BackendEvent>,
    ) -> Result<BackendEvent> {
        let request = json!({ "id": id, "batch": calls });
        {
            let mut guard = self
                .stdin
                .lock()
                .map_err(|_| anyhow!("backend stdin lock is poisoned"))?;
            let stdin = guard
                .as_mut()
                .ok_or_else(|| anyhow!("backend stdin is not available"))?;
            writeln!(stdin, "{request}")?;
            stdin.flush()?;
        }

        loop {
            let mut line = String::new();
            let read = self.stdout.read_line(&mut line)?;
            if read == 0 {
                return Err(anyhow!(
                    "The Polymind backend exited before responding. Run `polymind tui-api call summary` to diagnose."
                ));
            }

            let value: Value = serde_json::from_str(line.trim())
                .context("invalid JSON from the Polymind backend")?;
            if value.get("event").and_then(Value::as_str) == Some("approval") {
                let approval: ApprovalRequest = serde_json::from_value(value)
                    .context("invalid approval event from the Polymind backend")?;
                let _ = events.send(BackendEvent {
                    id,
                    approval: Some(approval),
                    ..Default::default()
                });
                continue;
            }

            let envelope: Envelope = serde_json::from_value(value)
                .context("invalid response from the Polymind backend")?;
            if let Some(response_id) = envelope.id {
                if response_id != id {
                    return Err(anyhow!(
                        "Backend response id mismatch: expected {id}, got {response_id}"
                    ));
                }
            }

            if !envelope.ok {
                return Ok(BackendEvent {
                    id,
                    items: Vec::new(),
                    error: envelope
                        .error
                        .or_else(|| Some("Unknown backend error".to_string())),
                    ..Default::default()
                });
            }

            let items = if let Some(batch) = envelope.results {
                batch
                    .into_iter()
                    .map(|item| ItemResult {
                        result: if item.ok {
                            Ok(item.result.unwrap_or(Value::Null))
                        } else {
                            Err(item
                                .error
                                .unwrap_or_else(|| "Unknown backend error".to_string()))
                        },
                    })
                    .collect()
            } else {
                vec![ItemResult {
                    result: Ok(envelope.result.unwrap_or(Value::Null)),
                }]
            };

            return Ok(BackendEvent {
                id,
                items,
                error: None,
                ..Default::default()
            });
        }
    }

    fn kill(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        if let Ok(mut guard) = self.stdin.lock() {
            *guard = None;
        }
        self.pid.store(0, Ordering::SeqCst);
    }
}

#[cfg(unix)]
fn terminate(pid: u32) {
    let _ = Command::new("kill")
        .arg(pid.to_string())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

#[cfg(windows)]
fn terminate(pid: u32) {
    let _ = Command::new("taskkill")
        .args(["/PID", &pid.to_string(), "/F"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

#[derive(Debug, Deserialize)]
struct Envelope {
    id: Option<u64>,
    ok: bool,
    #[serde(default)]
    results: Option<Vec<BatchItem>>,
    #[serde(default)]
    result: Option<Value>,
    #[serde(default)]
    error: Option<String>,
}

#[derive(Debug, Deserialize)]
struct BatchItem {
    ok: bool,
    #[serde(default)]
    result: Option<Value>,
    #[serde(default)]
    error: Option<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn serializes_batch_requests() {
        let calls = vec![
            Call::empty("summary"),
            Call::new("search_models", json!({"query": "qwen"})),
        ];
        let request = json!({"id": 7, "batch": calls});
        assert_eq!(request["id"], 7);
        assert_eq!(request["batch"][0]["method"], "summary");
        assert_eq!(request["batch"][1]["args"]["query"], "qwen");
    }

    #[test]
    fn dummy_backend_accepts_requests_without_a_process() {
        let backend = BackendHandle::dummy();
        backend
            .request(1, vec![Call::empty("summary")])
            .expect("dummy request should succeed");
        assert!(backend.try_recv().is_none());
    }

    #[cfg(unix)]
    fn fake_spec(script: &str) -> CommandSpec {
        CommandSpec {
            program: "sh".to_string(),
            args: vec!["-c".to_string(), script.to_string()],
            cwd: None,
        }
    }

    #[cfg(unix)]
    #[test]
    fn persistent_process_round_trips_json_events() {
        let spec = fake_spec(
            "IFS= read -r line; printf '%s\\n' '{\"id\":1,\"ok\":true,\"results\":[{\"ok\":true,\"result\":{\"value\":42}},{\"ok\":false,\"error\":\"boom\"}]}'",
        );
        let pid = Arc::new(AtomicU32::new(0));
        let stdin = Arc::new(Mutex::new(None));
        let mut process =
            BackendProcess::spawn(&spec, pid.clone(), stdin).expect("spawn fake backend");
        let (event_tx, _event_rx) = mpsc::channel();

        let event = process
            .request(1, &[Call::empty("one"), Call::empty("two")], &event_tx)
            .expect("round trip");

        assert_eq!(event.id, 1);
        assert_eq!(event.items.len(), 2);
        assert_eq!(
            event.items[0].value::<Value>().expect("first item")["value"],
            42
        );
        assert_eq!(event.items[1].result, Err("boom".to_string()));
        assert_ne!(pid.load(Ordering::SeqCst), 0);

        process.kill();
        assert_eq!(pid.load(Ordering::SeqCst), 0);
    }

    #[cfg(unix)]
    #[test]
    fn approval_events_are_forwarded_before_the_result() {
        let spec = fake_spec(
            "IFS= read -r line; printf '%s\\n' '{\"event\":\"approval\",\"tool\":\"write_file\",\"permission\":\"fs_write\",\"args\":{\"path\":\"/tmp/x\"}}'; printf '%s\\n' '{\"id\":1,\"ok\":true,\"result\":\"done\"}'",
        );
        let pid = Arc::new(AtomicU32::new(0));
        let stdin = Arc::new(Mutex::new(None));
        let mut process = BackendProcess::spawn(&spec, pid, stdin).expect("spawn fake backend");
        let (event_tx, event_rx) = mpsc::channel();

        let event = process
            .request(1, &[Call::empty("agent_ask")], &event_tx)
            .expect("round trip");

        let approval = event_rx.try_recv().expect("approval event");
        assert_eq!(approval.id, 1);
        let request = approval.approval.expect("approval payload");
        assert_eq!(request.tool, "write_file");
        assert_eq!(request.permission, "fs_write");
        assert_eq!(request.args["path"], "/tmp/x");
        assert_eq!(event.items[0].value::<Value>().unwrap(), "done");
    }

    #[cfg(unix)]
    #[test]
    fn approval_responses_round_trip_through_stdin() {
        let spec = fake_spec(
            "IFS= read -r approval; IFS= read -r request; printf '%s\\n' '{\"event\":\"approval\",\"tool\":\"shell\",\"permission\":\"shell\",\"args\":{}}'; printf '{\"id\":1,\"ok\":true,\"result\":%s}\\n' \"$approval\"",
        );
        let pid = Arc::new(AtomicU32::new(0));
        let stdin = Arc::new(Mutex::new(None));
        let mut process =
            BackendProcess::spawn(&spec, pid, Arc::clone(&stdin)).expect("spawn fake backend");
        let (event_tx, event_rx) = mpsc::channel();

        {
            let mut guard = stdin.lock().expect("stdin lock");
            let handle = guard.as_mut().expect("backend stdin");
            writeln!(handle, "{}", json!({"id": 1, "approval": "once"})).expect("write approval");
            handle.flush().expect("flush approval");
        }

        let event = process
            .request(1, &[Call::empty("agent_ask")], &event_tx)
            .expect("round trip");

        let approval = event_rx.try_recv().expect("approval event");
        assert_eq!(approval.id, 1);
        assert!(approval.approval.is_some());
        assert_eq!(
            event.items[0].value::<Value>().unwrap(),
            json!({"id": 1, "approval": "once"})
        );
    }

    #[cfg(unix)]
    #[test]
    fn process_reports_an_id_mismatch() {
        let spec =
            fake_spec("IFS= read -r line; printf '%s\\n' '{\"id\":99,\"ok\":true,\"result\":1}'");
        let pid = Arc::new(AtomicU32::new(0));
        let stdin = Arc::new(Mutex::new(None));
        let mut process = BackendProcess::spawn(&spec, pid, stdin).expect("spawn fake backend");
        let (event_tx, _event_rx) = mpsc::channel();

        let error = process
            .request(1, &[Call::empty("one")], &event_tx)
            .expect_err("mismatched id should fail");

        assert!(error.to_string().contains("response id mismatch"));
        process.kill();
    }

    #[cfg(unix)]
    #[test]
    fn process_reports_early_exit() {
        let spec = fake_spec("exit 0");
        let pid = Arc::new(AtomicU32::new(0));
        let stdin = Arc::new(Mutex::new(None));
        let mut process = BackendProcess::spawn(&spec, pid, stdin).expect("spawn fake backend");
        let (event_tx, _event_rx) = mpsc::channel();

        let error = process
            .request(1, &[Call::empty("one")], &event_tx)
            .expect_err("exited process should fail");

        assert!(error.to_string().contains("exited before responding"));
        process.kill();
    }
}

#[cfg(all(test, unix))]
mod performance {
    use super::*;
    use std::time::{Duration, Instant};

    fn round_trip(handle: &mut BackendHandle, id: u64, calls: &[Call]) -> Duration {
        let started = Instant::now();
        handle.request(id, calls.to_vec()).expect("send request");
        let deadline = started + Duration::from_secs(30);
        loop {
            if let Some(event) = handle.try_recv() {
                if event.id == id {
                    assert!(event.error.is_none(), "{:?}", event.error);
                    return started.elapsed();
                }
            }
            assert!(Instant::now() < deadline, "backend response timed out");
            std::hint::spin_loop();
        }
    }

    fn report(name: &str, mut values: Vec<Duration>) {
        values.sort();
        let us = |value: Duration| value.as_secs_f64() * 1e6;
        let total: f64 = values.iter().copied().map(us).sum();
        let p50 = us(values[values.len() / 2]);
        let p95 = us(values[values.len() * 95 / 100 - 1]);
        println!(
            "{name}: n={} mean_us={:.1} p50_us={p50:.1} p95_us={p95:.1} min_us={:.1} max_us={:.1}",
            values.len(),
            total / values.len() as f64,
            us(values[0]),
            us(*values.last().expect("values"))
        );
    }

    #[test]
    #[ignore = "manual performance benchmark"]
    fn bench_bridge_latency() {
        let mut handle = BackendHandle::spawn().expect("spawn backend");
        let summary = [Call::empty("summary")];
        let doctor = [Call::empty("doctor")];
        let list_models = [Call::empty("list_models")];
        let dashboard = [
            Call::empty("summary"),
            Call::empty("doctor"),
            Call::empty("list_models"),
        ];

        let cold = round_trip(&mut handle, 1, &dashboard);
        println!(
            "rust bridge cold dashboard: {:.1} ms",
            cold.as_secs_f64() * 1000.0
        );

        for id in 2..22 {
            round_trip(&mut handle, id, &dashboard);
        }

        for (name, calls, count) in [
            ("rust bridge summary", &summary[..], 500),
            ("rust bridge doctor", &doctor[..], 500),
            ("rust bridge list_models", &list_models[..], 500),
            ("rust bridge dashboard batch", &dashboard[..], 500),
        ] {
            let mut values = Vec::with_capacity(count);
            for index in 0..count {
                values.push(round_trip(&mut handle, 1000 + index as u64, calls));
            }
            report(name, values);
        }
    }
}
