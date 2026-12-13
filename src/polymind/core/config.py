"""Polymind configuration — reads/writes polymind.yaml in .polymind/."""

from __future__ import annotations

from pathlib import Path

import yaml

from polymind.core.paths import config_path

# ── Default configuration ────────────────────────────────────
DEFAULTS = {
    "logging": {
        "enabled": True,
        "max_bytes": 5 * 1024 * 1024,  # 5 MB per log file
        "backup_count": 3,  # Keep 3 rotated files
        "max_age_days": 7,  # Delete logs older than N days
        "max_total_files": 10,  # Max total log files in .logs/
        "max_total_size_mb": 50,  # Max total size of all logs combined
    },
    "pipeline": {
        "max_concurrent": 1,
        "timeout_seconds": 120,
        "max_retries": 1,
        "min_task_score": 0.5,
    },
    "agent": {
        "max_steps": 15,
        "max_tool_calls_per_step": 5,
        "max_tokens": 1024,
        "temperature": 0.2,
        "tool_mode": "auto",
        "max_observation_chars": 6000,
        "context_reserve_tokens": 512,
        "read_only": False,
        "network_allowed": True,
        "sandbox_policy": "basic",
        "allowed_dirs": [],
        "auto_approved_skills": [],
        "require_approval_for": ["fs_write", "shell", "python", "network"],
        "blocked_commands": [
            "rm -rf /",
            "mkfs",
            "dd if=",
            ":(){:|:&};:",
            "chmod -R 777 /",
        ],
        "max_output_bytes": 102400,
        "timeout_seconds": 30,
        "memory": {
            "enabled": True,
            "compaction": True,
            "summarize": True,
            "compact_threshold": 0.80,
            "compact_target": 0.45,
            "preserve_turns": 3,
            "observation_keep_chars": 400,
            "summary_max_tokens": 400,
            "summary_input_tokens": 4096,
            "max_summary_chars": 4000,
            "min_compact_tokens": 512,
            "long_term": True,
            "auto_capture": True,
            "max_memories": 500,
            "recall_limit": 8,
            "recall_chars": 1200,
            "sessions": True,
            "max_sessions": 20,
        },
    },
}


def load_config() -> dict:
    """Load polymind.yaml, merging with defaults for missing keys."""
    path = config_path()
    cfg = dict(DEFAULTS)

    if path.exists():
        try:
            with path.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            # Deep merge
            for section, values in data.items():
                if isinstance(values, dict) and section in cfg:
                    cfg[section] = {**cfg[section], **values}
                else:
                    cfg[section] = values
        except Exception:
            pass

    return cfg


def save_config(cfg: dict) -> Path:
    """Write polymind.yaml."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False, default_flow_style=False)

    return path


def get_logging_config() -> dict:
    """Get just the logging section of the config."""
    return load_config().get("logging", DEFAULTS["logging"])


def get_agent_config() -> dict:
    """Get the agent section, merged with defaults."""
    return load_config().get("agent", DEFAULTS["agent"])


def get_memory_config() -> dict:
    """Get the agent.memory section, merged with nested defaults."""
    defaults = DEFAULTS["agent"]["memory"]
    configured = get_agent_config().get("memory") or {}
    if not isinstance(configured, dict):
        configured = {}
    return {**defaults, **configured}


def update_agent_config(**kwargs) -> dict:
    """Update agent config keys and save."""
    cfg = load_config()
    agent_cfg = {**DEFAULTS["agent"], **cfg.get("agent", {})}
    agent_cfg.update(kwargs)
    cfg["agent"] = agent_cfg
    save_config(cfg)
    return agent_cfg


def update_logging_config(**kwargs) -> dict:
    """Update logging config keys and save."""
    cfg = load_config()
    logging_cfg = cfg.get("logging", {})
    logging_cfg.update(kwargs)
    cfg["logging"] = logging_cfg
    save_config(cfg)
    return logging_cfg
