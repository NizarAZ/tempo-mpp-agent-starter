#!/usr/bin/env python3
"""Low-cost Tempo agent for small daily MPP tasks with optional payments."""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import subprocess
import time
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import tempo_helper as helper


ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = ROOT / "tempo_agent_state.json"
RUNTIME_LOG_PATH = ROOT / "tempo_agent_runtime.log"
LOCK_PATH = ROOT / "tempo_agent.lock"
STOP_PATH = ROOT / "tempo_agent.stop"
MANUAL_TRACKER_PATH = ROOT / "manual_wallet_activity.csv"
DAILY_SERVICE_LOG_PATH = ROOT / "logs" / "daily_services.log"
MPP_SCRIPT_PATH = ROOT / "scripts" / "tempo_mpp.mjs"

MAX_RECENT_RESULTS = 10
DEFAULT_ALLOWED_MPP_CATEGORIES = ("research",)
DEFAULT_PAYMENT_AMOUNTS = ("0.01", "0.02", "0.03", "0.04", "0.05")
DEFAULT_DAILY_MAX_SPEND_USDC = 1.0
WORKFLOW_TEMPLATE_FIELDS = (
    "query",
    "mpp_input",
    "email_subject",
    "email_text",
    "email_to",
    "objective",
    "image_prompt",
    "travel_origin",
    "travel_destination",
    "travel_date",
    "shopping_query",
    "urls",
)
TEMPO_DOC_URLS = (
    "https://docs.tempo.xyz/guide/building-with-ai",
    "https://tempo.xyz/blog/mainnet",
)
AI_EDITOR_RESEARCH_QUERY = (
    "Research the top 5 AI code editor tools for coding agents. "
    "Return concise bullets with strengths, weaknesses, pricing posture, and best-fit users."
)
AI_EDITOR_BRANDING_QUERY = "Find current themes in AI code editor branding and website messaging."
MPP_SERVICE_ESTIMATED_COST_USDC: dict[str, float] = {
    "brave_search": 0.035,
    "codex_wallet_stats": 0.001,
    "exa_contents": 0.005,
    "exa_answer": 0.01,
    "parallel_search": 0.01,
    "parallel_extract": 0.01,
    "openai_embeddings": 0.0001,
    "perplexity_embed": 0.001,
    "perplexity_search": 0.00575,
    "fal_flux_schnell": 0.003,
    "stableemail_send": 0.02,
    "stabletravel_flights": 0.054,
    "stableenrich_search": 0.02,
}
FIXED_MPP_SERVICE_QUERIES = {
    "brave_search": "Tempo MPP ecosystem news",
    "codex_wallet_stats": "wallet PnL and recent transactions for 0x370bb4b5cc3b2f75aa97636ce9db9325b7177564",
    "parallel_search": "MPP agent use cases 2026",
}
QUOTA_ERROR_PATTERNS = (
    "compute time quota",
    "quota exceeded",
    "exceeded the quota",
    "upgrade your plan to increase limits",
)
EMAIL_RECIPIENT_ERROR_PATTERNS = (
    "invalid recipient",
    "invalid email",
    "recipient address",
    "mailbox unavailable",
    "mailbox does not exist",
    "user unknown",
    "no such user",
    "bad recipient",
    "unknown recipient",
    "email address is not verified",
    "550 ",
    "553 ",
    "5.1.1",
)
MPP_WORKFLOW_PRESETS: dict[str, dict[str, Any]] = {
    "wallet_email_report": {
        "label": "Research + Email report",
        "steps": (
            {
                "category": "research",
                "service": "exa_answer",
                "query": AI_EDITOR_RESEARCH_QUERY,
            },
            {
                "category": "email",
                "service": "stableemail_send",
                "email_subject": "Tempo wallet task report: top AI code editors",
                "email_text": "Please send this short report based on the previous research step:\n\n{previous_summary}",
            },
        ),
    },
    "wallet_travel_brief": {
        "label": "Travel + Research brief",
        "steps": (
            {
                "category": "travel",
                "service": "stabletravel_flights",
                "travel_origin": "SFO",
                "travel_destination": "JFK",
                "travel_date": "2026-04-15",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Summarize these flight search results and suggest the best option in 4 bullets:\n{previous_summary}",
            },
        ),
    },
    "wallet_shopping_brief": {
        "label": "Shopping + Research brief",
        "steps": (
            {
                "category": "shopping",
                "service": "stableenrich_search",
                "shopping_query": "AI code editor companies",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Turn these prospecting results into a short competitive landscape note:\n{previous_summary}",
            },
        ),
    },
    "wallet_creative_brief": {
        "label": "Research + Creative concept",
        "steps": (
            {
                "category": "research",
                "service": "perplexity_search",
                "query": AI_EDITOR_BRANDING_QUERY,
            },
            {
                "category": "creative",
                "service": "fal_flux_schnell",
                "image_prompt": "Create a clean marketing visual inspired by this brief:\n{previous_summary}",
            },
        ),
    },
    "research_exa_search": {
        "label": "Research single: Exa search",
        "steps": (
            {
                "category": "research",
                "service": "exa_search",
                "query": "Tempo mainnet agent payments provider landscape 2026",
            },
        ),
    },
    "research_exa_contents": {
        "label": "Research single: Exa contents",
        "steps": (
            {
                "category": "research",
                "service": "exa_contents",
                "urls": TEMPO_DOC_URLS,
            },
        ),
    },
    "research_exa_answer": {
        "label": "Research single: Exa answer",
        "steps": (
            {
                "category": "research",
                "service": "exa_answer",
                "query": AI_EDITOR_RESEARCH_QUERY,
            },
        ),
    },
    "research_parallel_search": {
        "label": "Research single: Parallel search",
        "steps": (
            {
                "category": "research",
                "service": "parallel_search",
                "query": "Tempo mainnet stablecoin agent commerce examples",
            },
        ),
    },
    "research_parallel_extract": {
        "label": "Research single: Parallel extract",
        "steps": (
            {
                "category": "research",
                "service": "parallel_extract",
                "urls": TEMPO_DOC_URLS,
                "objective": "Summarize key Tempo mainnet and MPP implementation details in concise bullets.",
            },
        ),
    },
    "research_perplexity_embed": {
        "label": "Research single: Perplexity embed",
        "steps": (
            {
                "category": "research",
                "service": "perplexity_embed",
                "mpp_input": "Tempo mainnet supports machine payments and stablecoin-native agent commerce.",
            },
        ),
    },
    "research_perplexity_search": {
        "label": "Research single: Perplexity search",
        "steps": (
            {
                "category": "research",
                "service": "perplexity_search",
                "query": AI_EDITOR_BRANDING_QUERY,
            },
        ),
    },
    "email_exa_report": {
        "label": "Research + Email: Exa answer",
        "steps": (
            {
                "category": "research",
                "service": "exa_answer",
                "query": AI_EDITOR_RESEARCH_QUERY,
            },
            {
                "category": "email",
                "service": "stableemail_send",
                "email_subject": "Tempo agent report: AI coding editors",
                "email_text": "Send this concise report from the previous research step:\n\n{previous_summary}",
            },
        ),
    },
    "email_parallel_report": {
        "label": "Research + Email: Parallel extract",
        "steps": (
            {
                "category": "research",
                "service": "parallel_extract",
                "urls": TEMPO_DOC_URLS,
                "objective": "Produce a short implementation note for Tempo MPP usage.",
            },
            {
                "category": "email",
                "service": "stableemail_send",
                "email_subject": "Tempo agent note: MPP implementation snapshot",
                "email_text": "Send this extracted implementation note:\n\n{previous_summary}",
            },
        ),
    },
    "shopping_enrich_brief": {
        "label": "Shopping + Research brief",
        "steps": (
            {
                "category": "shopping",
                "service": "stableenrich_search",
                "shopping_query": "AI code editor companies",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Turn these prospecting results into a short competitive landscape note:\n{previous_summary}",
            },
        ),
    },
    "shopping_enrich_email": {
        "label": "Shopping + Research + Email",
        "steps": (
            {
                "category": "shopping",
                "service": "stableenrich_search",
                "shopping_query": "AI code editor companies",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Summarize these shopping/prospecting results into 5 concise bullets:\n{previous_summary}",
            },
            {
                "category": "email",
                "service": "stableemail_send",
                "email_subject": "Tempo shopping brief: AI code editor companies",
                "email_text": "Send this short shopping brief:\n\n{previous_summary}",
            },
        ),
    },
    "creative_perplexity_flux": {
        "label": "Research + Creative: Perplexity -> Flux",
        "steps": (
            {
                "category": "research",
                "service": "perplexity_search",
                "query": AI_EDITOR_BRANDING_QUERY,
            },
            {
                "category": "creative",
                "service": "fal_flux_schnell",
                "image_prompt": "Create a clean product visual inspired by this brand brief:\n{previous_summary}",
            },
        ),
    },
    "creative_exa_flux": {
        "label": "Research + Creative: Exa contents -> Flux",
        "steps": (
            {
                "category": "research",
                "service": "exa_contents",
                "urls": TEMPO_DOC_URLS,
            },
            {
                "category": "creative",
                "service": "fal_flux_schnell",
                "image_prompt": "Create a clean marketing visual inspired by these source notes:\n{previous_summary}",
            },
        ),
    },
    "travel_flights_brief": {
        "label": "Travel + Research brief",
        "steps": (
            {
                "category": "travel",
                "service": "stabletravel_flights",
                "travel_origin": "SFO",
                "travel_destination": "JFK",
                "travel_date": "2026-04-15",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Summarize these flight search results and suggest the best option in 4 bullets:\n{previous_summary}",
            },
        ),
    },
    "travel_flights_email": {
        "label": "Travel + Research + Email",
        "steps": (
            {
                "category": "travel",
                "service": "stabletravel_flights",
                "travel_origin": "SFO",
                "travel_destination": "JFK",
                "travel_date": "2026-04-15",
            },
            {
                "category": "research",
                "service": "exa_answer",
                "query": "Summarize these flight search results in concise bullets for email delivery:\n{previous_summary}",
            },
            {
                "category": "email",
                "service": "stableemail_send",
                "email_subject": "Tempo travel brief: SFO to JFK options",
                "email_text": "Send this short travel brief:\n\n{previous_summary}",
            },
        ),
    },
}


@dataclass(frozen=True)
class AgentAction:
    kind: str
    name: str
    wallet: str
    estimated_cost_usdc: float = 0.0
    amount: str | None = None
    counterparty: str | None = None
    category: str | None = None
    service: str | None = None
    workflow: str | None = None
    workflow_instance: int | None = None
    workflow_step: int | None = None
    workflow_total: int | None = None
    query: str | None = None
    mpp_input: str | None = None
    email_subject: str | None = None
    email_text: str | None = None
    email_to: str | None = None
    objective: str | None = None
    image_prompt: str | None = None
    travel_origin: str | None = None
    travel_destination: str | None = None
    travel_date: str | None = None
    shopping_query: str | None = None
    urls: tuple[str, ...] | None = None


def log_runtime(message: str) -> None:
    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with RUNTIME_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] {message}\n")


def ensure_manual_tracker_exists() -> None:
    if MANUAL_TRACKER_PATH.exists():
        return
    with MANUAL_TRACKER_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "date_local",
                "date_utc",
                "wallet_label",
                "wallet_address",
                "category",
                "step",
                "status",
                "tx_hash",
                "proof",
                "service",
                "token",
                "amount",
                "estimated_cost_usd",
                "official_surface",
                "notes",
            ]
        )


def append_manual_tracker(
    *,
    wallet_label: str,
    wallet_address: str,
    category: str,
    step: str,
    status: str,
    tx_hash: str = "",
    proof: str = "",
    service: str = "",
    token: str = "",
    amount: str = "",
    estimated_cost_usd: str = "",
    official_surface: str = "",
    notes: str = "",
) -> None:
    ensure_manual_tracker_exists()
    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    now_local = now_utc.astimezone(get_timezone())
    with MANUAL_TRACKER_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                now_local.strftime("%Y-%m-%d %H:%M:%S %Z"),
                now_utc.isoformat(),
                wallet_label,
                wallet_address.lower(),
                category,
                step,
                status,
                tx_hash.lower(),
                proof,
                service,
                token,
                amount,
                estimated_cost_usd,
                official_surface,
                notes,
            ]
        )


def ensure_daily_service_log_exists() -> None:
    DAILY_SERVICE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DAILY_SERVICE_LOG_PATH.exists():
        return
    with DAILY_SERVICE_LOG_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["timestamp", "service", "query", "cost", "result_summary"])


def append_daily_service_log(*, timestamp: str, service: str, query: str, cost: str, result_summary: str) -> None:
    ensure_daily_service_log_exists()
    with DAILY_SERVICE_LOG_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([timestamp, service, query, cost, result_summary])


def parse_csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    values: list[str] = []
    for item in raw.split(","):
        value = item.strip()
        if not value or value in values:
            continue
        values.append(value)
    if not values:
        return default
    return tuple(values)


def parse_csv_values(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return tuple()
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = str(raw).split(",")
    values: list[str] = []
    for item in items:
        value = str(item).strip()
        if not value or value in values:
            continue
        values.append(value)
    return tuple(values)


def parse_bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    helper.fatal(f"invalid boolean for {name}: {raw}")


def parse_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f"invalid integer for {name}: {raw}") from exc


def parse_float_env(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise SystemExit(f"invalid float for {name}: {raw}") from exc


def parse_mpp_workflow_names() -> tuple[str, ...]:
    names = parse_csv_env("TEMPO_AGENT_MPP_WORKFLOWS", tuple())
    invalid = [name for name in names if name not in MPP_WORKFLOW_PRESETS]
    if invalid:
        helper.fatal(
            "TEMPO_AGENT_MPP_WORKFLOWS contains unknown workflow(s): "
            + ", ".join(invalid)
            + ". valid workflows: "
            + ", ".join(sorted(MPP_WORKFLOW_PRESETS))
        )
    return names


def get_timezone() -> ZoneInfo:
    return ZoneInfo(os.environ.get("TEMPO_AGENT_TIMEZONE", "UTC"))


def local_now() -> datetime:
    return datetime.now(timezone.utc).astimezone(get_timezone())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        log_runtime("state file is invalid JSON; resetting")
        return {}


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def pick_payment_amount() -> str:
    amounts = parse_csv_env("TEMPO_AGENT_PAYMENT_AMOUNTS", DEFAULT_PAYMENT_AMOUNTS)
    return random.choice(amounts)


def is_address_target(value: str | None) -> bool:
    candidate = str(value or "").strip().lower()
    return candidate.startswith("0x") and len(candidate) == 42


def choose_recipient(signer_wallet: str, recipients: tuple[str, ...], state: dict[str, Any]) -> str:
    eligible = [wallet for wallet in recipients if wallet != signer_wallet or is_address_target(wallet)]
    if not eligible:
        log_runtime(
            "no distinct payment recipient configured; falling back to signer wallet for payment action"
        )
        return signer_wallet
    last_recipient = state.get("last_payment_recipient", "")
    for wallet in eligible:
        if wallet != last_recipient:
            return wallet
    return eligible[0]


def rotate_items_by_date(items: tuple[str, ...], current_local_date: date) -> tuple[str, ...]:
    if not items:
        return tuple()
    offset = current_local_date.toordinal() % len(items)
    return items[offset:] + items[:offset]


def get_config() -> dict[str, Any]:
    wallet_profiles = helper.get_wallet_profiles()
    signer_profiles = helper.get_signing_wallet_profiles()
    address_profiles = helper.get_address_wallet_profiles()

    signer_wallet = os.environ.get("TEMPO_AGENT_SIGNER_WALLET", signer_profiles[0]).strip().lower()
    if signer_wallet not in signer_profiles:
        helper.fatal(
            f"TEMPO_AGENT_SIGNER_WALLET={signer_wallet} is invalid. Valid signing wallets: {', '.join(signer_profiles)}"
        )

    recipient_wallets = parse_csv_env(
        "TEMPO_AGENT_RECIPIENT_WALLETS",
        tuple(profile for profile in address_profiles if profile != signer_wallet) or tuple(address_profiles),
    )
    recipient_addresses = parse_csv_env("TEMPO_AGENT_RECIPIENT_ADDRESSES", tuple())
    recipient_targets = tuple(dict.fromkeys(recipient_wallets + recipient_addresses))
    for wallet in recipient_targets:
        if is_address_target(wallet):
            continue
        if wallet not in address_profiles:
            helper.fatal(
                f"TEMPO_AGENT_RECIPIENT_WALLETS contains invalid wallet {wallet}. Valid address wallets: {', '.join(address_profiles)}"
            )

    payment_enabled = parse_bool_env("TEMPO_AGENT_ENABLE_PAYMENTS", True)
    mpp_enabled = parse_bool_env("TEMPO_AGENT_ENABLE_MPP", True)
    if not payment_enabled and not mpp_enabled:
        helper.fatal("At least one of TEMPO_AGENT_ENABLE_PAYMENTS or TEMPO_AGENT_ENABLE_MPP must be true")
    manual_only = parse_bool_env("TEMPO_AGENT_MANUAL_ONLY", False)

    allowed_mpp_categories = parse_csv_env(
        "TEMPO_AGENT_MPP_CATEGORIES",
        DEFAULT_ALLOWED_MPP_CATEGORIES,
    )
    mpp_workflows = parse_mpp_workflow_names()
    daily_min_actions = parse_int_env("TEMPO_AGENT_MIN_DAILY_ACTIONS", 2)
    daily_max_actions = parse_int_env("TEMPO_AGENT_MAX_DAILY_ACTIONS", 3)
    if daily_min_actions <= 0 or daily_max_actions <= 0 or daily_min_actions > daily_max_actions:
        helper.fatal("TEMPO_AGENT_MIN_DAILY_ACTIONS / TEMPO_AGENT_MAX_DAILY_ACTIONS are invalid")

    active_start_hour = parse_int_env("TEMPO_AGENT_ACTIVE_START_HOUR", 9)
    active_end_hour = parse_int_env("TEMPO_AGENT_ACTIVE_END_HOUR", 22)
    if not (0 <= active_start_hour <= 23 and 1 <= active_end_hour <= 24 and active_start_hour < active_end_hour):
        helper.fatal("TEMPO_AGENT_ACTIVE_START_HOUR / TEMPO_AGENT_ACTIVE_END_HOUR are invalid")

    daily_max_spend_usdc = parse_float_env("TEMPO_AGENT_DAILY_MAX_SPEND_USDC", DEFAULT_DAILY_MAX_SPEND_USDC)
    if daily_max_spend_usdc <= 0:
        helper.fatal("TEMPO_AGENT_DAILY_MAX_SPEND_USDC must be greater than zero")
    mpp_daily_max_spend_usdc = parse_float_env("TEMPO_AGENT_MPP_DAILY_MAX_SPEND_USDC", daily_max_spend_usdc)
    if mpp_daily_max_spend_usdc <= 0:
        helper.fatal("TEMPO_AGENT_MPP_DAILY_MAX_SPEND_USDC must be greater than zero")

    failure_backoff_seconds = parse_int_env("TEMPO_AGENT_FAILURE_BACKOFF_SECONDS", 900)
    max_retries_per_action = parse_int_env("TEMPO_AGENT_MAX_RETRIES_PER_ACTION", 3)
    if failure_backoff_seconds < 60:
        helper.fatal("TEMPO_AGENT_FAILURE_BACKOFF_SECONDS must be at least 60")
    if max_retries_per_action <= 0:
        helper.fatal("TEMPO_AGENT_MAX_RETRIES_PER_ACTION must be greater than zero")

    return {
        "wallet_profiles": wallet_profiles,
        "signer_wallet": signer_wallet,
        "recipient_wallets": recipient_targets,
        "email_recipients": parse_csv_env("TEMPO_MPP_EMAIL_TO", tuple()),
        "email_fallback_recipients": parse_csv_env("TEMPO_MPP_EMAIL_FALLBACK_TO", tuple()),
        "payment_enabled": payment_enabled,
        "mpp_enabled": mpp_enabled,
        "manual_only": manual_only,
        "fee_token": os.environ.get("TEMPO_AGENT_FEE_TOKEN", "USDC.e").strip() or "USDC.e",
        "payment_token": os.environ.get("TEMPO_AGENT_PAYMENT_TOKEN", "USDC.e").strip() or "USDC.e",
        "allowed_mpp_categories": allowed_mpp_categories,
        "allowed_mpp_services": parse_csv_env("TEMPO_AGENT_MPP_ALLOWED_SERVICES", tuple()),
        "mpp_workflows": mpp_workflows,
        "mpp_service_rotation": parse_csv_env("TEMPO_AGENT_MPP_SERVICE_ROTATION", tuple()),
        "daily_min_actions": daily_min_actions,
        "daily_max_actions": daily_max_actions,
        "active_start_hour": active_start_hour,
        "active_end_hour": active_end_hour,
        "daily_max_spend_usdc": daily_max_spend_usdc,
        "mpp_daily_max_spend_usdc": mpp_daily_max_spend_usdc,
        "failure_backoff_seconds": failure_backoff_seconds,
        "max_retries_per_action": max_retries_per_action,
        "workflow_step_gap_seconds": parse_int_env("TEMPO_AGENT_WORKFLOW_STEP_GAP_SECONDS", 300),
        "heartbeat_seconds": parse_int_env("TEMPO_AGENT_HEARTBEAT_SECONDS", 60),
        "startup_delay_seconds": parse_int_env("TEMPO_AGENT_STARTUP_DELAY_SECONDS", 0),
        "mpp_max_charge": os.environ.get("TEMPO_AGENT_MPP_MAX_CHARGE", "0.01").strip() or "0.01",
        "manual_surface": os.environ.get("TEMPO_AGENT_SURFACE_LABEL", "tempo-agent").strip() or "tempo-agent",
    }


def build_mpp_category_plan(allowed_categories: tuple[str, ...], target: int) -> list[str]:
    categories = list(dict.fromkeys(allowed_categories))
    if not categories or target <= 0:
        return []

    planned: list[str] = []
    while len(planned) < target:
        cycle = categories[:]
        random.shuffle(cycle)
        for category in cycle:
            planned.append(category)
            if len(planned) >= target:
                break
    return planned


def get_workflow_services(workflow_name: str) -> tuple[str, ...]:
    workflow = MPP_WORKFLOW_PRESETS[workflow_name]
    services: list[str] = []
    for step in workflow["steps"]:
        service_name = str(step.get("service", "")).strip()
        if service_name and service_name not in services:
            services.append(service_name)
    return tuple(services)


def get_service_failure_counts(state: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in state.get("daily_actions", []):
        service_name = str(item.get("service", "")).strip()
        if not service_name:
            continue
        if item.get("failed") or item.get("last_error"):
            counts[service_name] = counts.get(service_name, 0) + 1
    return counts


def get_blocked_mpp_services_for_today(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    today = local_now().date().isoformat()
    blocked: dict[str, dict[str, Any]] = {}
    for service_name, meta in state.get("blocked_mpp_services", {}).items():
        if not isinstance(meta, dict):
            continue
        if str(meta.get("date_local", "")) != today:
            continue
        blocked[str(service_name)] = meta
    return blocked


def is_mpp_service_blocked_today(state: dict[str, Any], service_name: str | None) -> bool:
    if not service_name:
        return False
    return service_name in get_blocked_mpp_services_for_today(state)


def estimate_workflow_cost_usdc(
    workflow_name: str,
    observed_overrides: dict[str, float] | None = None,
) -> float:
    return round(
        sum(
            estimate_service_cost_usdc(step.get("service"), observed_overrides)
            for step in MPP_WORKFLOW_PRESETS[workflow_name]["steps"]
        ),
        6,
    )


def build_mpp_workflow_plan(
    workflows: tuple[str, ...],
    target: int,
    state: dict[str, Any],
    observed_overrides: dict[str, float] | None = None,
) -> list[str]:
    names = list(dict.fromkeys(workflows))
    if not names or target <= 0:
        return []

    blocked_services = set(get_blocked_mpp_services_for_today(state))
    filtered_names = [
        name
        for name in names
        if not blocked_services.intersection(get_workflow_services(name))
    ]
    if filtered_names:
        names = filtered_names

    failure_counts = get_service_failure_counts(state)
    planned: list[str] = []
    cycle_covered_services: set[str] = set()
    cycle_candidates: list[str] = []
    while len(planned) < target:
        if not cycle_candidates:
            cycle_candidates = names[:]
            cycle_covered_services = set()

        scored: list[tuple[int, int, float, float, str]] = []
        for workflow_name in cycle_candidates:
            workflow_services = get_workflow_services(workflow_name)
            uncovered_services = sum(1 for service_name in workflow_services if service_name not in cycle_covered_services)
            failure_penalty = sum(failure_counts.get(service_name, 0) for service_name in workflow_services)
            workflow_cost = estimate_workflow_cost_usdc(workflow_name, observed_overrides)
            scored.append(
                (
                    uncovered_services,
                    -failure_penalty,
                    -workflow_cost,
                    random.random(),
                    workflow_name,
                )
            )

        scored.sort(reverse=True)
        chosen_workflow = scored[0][-1]
        planned.append(chosen_workflow)
        cycle_candidates.remove(chosen_workflow)
        cycle_covered_services.update(get_workflow_services(chosen_workflow))
    return planned


def parse_amount_usdc(value: Any) -> float:
    if value is None:
        return 0.0
    raw = str(value).strip()
    if not raw:
        return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def get_observed_service_cost_overrides(state: dict[str, Any]) -> dict[str, float]:
    observed: dict[str, float] = {}
    candidates: list[dict[str, Any]] = []

    for key in ("recent_results", "extra_results"):
        for item in state.get(key, []):
            if isinstance(item, dict):
                candidates.append(item)

    for item in state.get("daily_actions", []):
        result = item.get("result")
        if isinstance(result, dict):
            candidates.append(result)

    for result in candidates:
        service_name = str(result.get("service", "")).strip()
        amount = parse_amount_usdc(result.get("amount"))
        if not service_name or amount <= 0:
            continue
        previous = observed.get(service_name, 0.0)
        if amount > previous:
            observed[service_name] = amount

    return observed


def estimate_service_cost_usdc(service_name: str | None, observed_overrides: dict[str, float] | None = None) -> float:
    if not service_name:
        return 0.0
    if observed_overrides:
        observed_amount = observed_overrides.get(service_name)
        if observed_amount and observed_amount > 0:
            return float(observed_amount)
    return float(MPP_SERVICE_ESTIMATED_COST_USDC.get(service_name, 0.0))


def estimate_action_cost_usdc(action: AgentAction, observed_overrides: dict[str, float] | None = None) -> float:
    if action.kind == "payment":
        if not action.amount:
            return 0.0
        return parse_amount_usdc(action.amount)
    return estimate_service_cost_usdc(action.service, observed_overrides)


def estimate_actions_cost_usdc(
    actions: list[AgentAction],
    observed_overrides: dict[str, float] | None = None,
) -> float:
    return round(sum(estimate_action_cost_usdc(action, observed_overrides) for action in actions), 6)


def trim_actions_to_daily_budget(
    actions: list[AgentAction],
    daily_budget_usdc: float,
    observed_overrides: dict[str, float] | None = None,
) -> list[AgentAction]:
    if not actions:
        return []

    groups = group_actions_for_slots(actions)
    kept_groups: list[list[AgentAction]] = []
    current_total = 0.0

    for group in groups:
        group_cost = estimate_actions_cost_usdc(group, observed_overrides)
        if kept_groups and current_total + group_cost > daily_budget_usdc + 1e-9:
            continue
        if not kept_groups and group_cost > daily_budget_usdc + 1e-9:
            continue
        kept_groups.append(group)
        current_total = round(current_total + group_cost, 6)

    if not kept_groups:
        affordable = [
            group
            for group in groups
            if estimate_actions_cost_usdc(group, observed_overrides) <= daily_budget_usdc + 1e-9
        ]
        if affordable:
            affordable.sort(key=lambda group: estimate_actions_cost_usdc(group, observed_overrides))
            kept_groups.append(affordable[0])

    return [action for group in kept_groups for action in group]


def expand_mpp_workflow_actions(
    signer_wallet: str,
    workflow_name: str,
    instance_index: int,
    observed_overrides: dict[str, float] | None = None,
) -> list[AgentAction]:
    workflow = MPP_WORKFLOW_PRESETS[workflow_name]
    steps = workflow["steps"]
    total = len(steps)
    actions: list[AgentAction] = []
    for step_index, step in enumerate(steps, start=1):
        payload = {
            field: tuple(step[field]) if field == "urls" and field in step else step.get(field)
            for field in WORKFLOW_TEMPLATE_FIELDS
            if field in step
        }
        actions.append(
            AgentAction(
                kind="mpp",
                name=f"mppwf_{signer_wallet}_{workflow_name}_{instance_index}_{step_index}",
                wallet=signer_wallet,
                estimated_cost_usdc=estimate_service_cost_usdc(step["service"], observed_overrides),
                category=step["category"],
                service=step["service"],
                workflow=workflow_name,
                workflow_instance=instance_index,
                workflow_step=step_index,
                workflow_total=total,
                **payload,
            )
        )
    return actions


def group_actions_for_slots(actions: list[AgentAction]) -> list[list[AgentAction]]:
    groups: list[list[AgentAction]] = []
    for action in actions:
        key = (
            action.workflow or action.name,
            action.workflow_instance or 0,
        )
        if not groups:
            groups.append([action])
            continue
        previous = groups[-1][-1]
        previous_key = (
            previous.workflow or previous.name,
            previous.workflow_instance or 0,
        )
        if key == previous_key and action.workflow:
            groups[-1].append(action)
            continue
        groups.append([action])
    return groups


def build_fixed_mpp_rotation_actions(config: dict[str, Any], state: dict[str, Any]) -> list[AgentAction]:
    signer_wallet = config["signer_wallet"]
    observed_overrides = get_observed_service_cost_overrides(state)
    ordered_services = rotate_items_by_date(config["mpp_service_rotation"], local_now().date())
    actions: list[AgentAction] = []
    for index, service_name in enumerate(ordered_services, start=1):
        query = FIXED_MPP_SERVICE_QUERIES.get(service_name)
        actions.append(
            AgentAction(
                kind="mpp",
                name=f"mpp_{signer_wallet}_{service_name}_{index}",
                wallet=signer_wallet,
                estimated_cost_usdc=estimate_service_cost_usdc(service_name, observed_overrides),
                category="research",
                service=service_name,
                query=query,
            )
        )
    return actions


def build_daily_actions(config: dict[str, Any], state: dict[str, Any]) -> list[AgentAction]:
    target = random.randint(config["daily_min_actions"], config["daily_max_actions"])
    signer_wallet = config["signer_wallet"]
    observed_overrides = get_observed_service_cost_overrides(state)
    actions: list[AgentAction] = []

    if config["payment_enabled"]:
        recipient = choose_recipient(signer_wallet, config["recipient_wallets"], state)
        payment_amount = pick_payment_amount()
        actions.append(
            AgentAction(
                kind="payment",
                name=f"payment_{signer_wallet}_to_{recipient}",
                wallet=signer_wallet,
                estimated_cost_usdc=float(payment_amount),
                counterparty=recipient,
                amount=payment_amount,
            )
        )

    if not config["mpp_enabled"]:
        return actions[:target]

    mpp_actions: list[AgentAction]
    if config["mpp_service_rotation"]:
        mpp_actions = build_fixed_mpp_rotation_actions(config, state)
        mpp_actions = trim_actions_to_daily_budget(
            mpp_actions,
            config["mpp_daily_max_spend_usdc"],
            observed_overrides,
        )
        return actions + mpp_actions

    mpp_task_target = max(1, target - len(actions))
    if config["mpp_workflows"]:
        workflow_plan = build_mpp_workflow_plan(
            config["mpp_workflows"],
            mpp_task_target,
            state,
            observed_overrides,
        )
        mpp_actions = []
        for instance_index, workflow_name in enumerate(workflow_plan, start=1):
            mpp_actions.extend(
                expand_mpp_workflow_actions(signer_wallet, workflow_name, instance_index, observed_overrides)
            )
        mpp_actions = trim_actions_to_daily_budget(
            mpp_actions,
            config["mpp_daily_max_spend_usdc"],
            observed_overrides,
        )
        return actions + mpp_actions

    mpp_category_plan = build_mpp_category_plan(config["allowed_mpp_categories"], mpp_task_target)
    mpp_actions = []
    for index, category in enumerate(mpp_category_plan, start=1):
        suffix = "" if index == 1 else f"_{len(actions)+1}"
        mpp_actions.append(
            AgentAction(
                kind="mpp",
                name=f"mpp_{signer_wallet}_{category}{suffix}",
                wallet=signer_wallet,
                estimated_cost_usdc=0.01,
                category=category,
            )
        )
    mpp_actions = trim_actions_to_daily_budget(
        mpp_actions,
        config["mpp_daily_max_spend_usdc"],
        observed_overrides,
    )
    return actions + mpp_actions


def refresh_daily_estimates(state: dict[str, Any]) -> None:
    daily_actions = state.get("daily_actions", [])
    if not daily_actions:
        return

    observed_overrides = get_observed_service_cost_overrides(state)
    total = 0.0
    payment_total = 0.0
    for item in daily_actions:
        service_name = item.get("service")
        result = item.get("result") if isinstance(item.get("result"), dict) else None
        if result:
            observed_amount = parse_amount_usdc(result.get("amount"))
            if observed_amount > 0:
                item["estimated_cost_usdc"] = observed_amount
        elif service_name and service_name in observed_overrides:
            observed_amount = observed_overrides[service_name]
            if observed_amount > 0:
                item["estimated_cost_usdc"] = observed_amount

        estimated_cost = parse_amount_usdc(item.get("estimated_cost_usdc"))
        if item.get("kind") == "payment":
            payment_total += estimated_cost
        else:
            total += estimated_cost

    state["observed_service_costs"] = observed_overrides
    state["daily_estimated_cost_usdc"] = round(total, 6)
    state["payment_daily_estimated_usdc"] = round(payment_total, 6)


def is_quota_error(error: str) -> bool:
    lowered = error.lower()
    return any(pattern in lowered for pattern in QUOTA_ERROR_PATTERNS)


def is_email_recipient_error(error: str) -> bool:
    lowered = error.lower()
    return any(pattern in lowered for pattern in EMAIL_RECIPIENT_ERROR_PATTERNS)


def resolve_email_recipients(
    action: dict[str, Any],
    matched_item: dict[str, Any],
    config: dict[str, Any],
) -> tuple[str, ...]:
    for candidate in (
        action.get("email_to"),
        matched_item.get("email_to"),
        config.get("email_recipients", tuple()),
    ):
        values = parse_csv_values(candidate)
        if values:
            return values
    return tuple()


def apply_email_fallback_if_needed(
    state: dict[str, Any],
    action: dict[str, Any],
    matched_item: dict[str, Any],
    error: str,
    config: dict[str, Any],
) -> bool:
    if str(action.get("service", "")).strip() != "stableemail_send":
        return False
    if is_quota_error(error) or not is_email_recipient_error(error):
        return False

    fallback_recipients = tuple(config.get("email_fallback_recipients", tuple()))
    if not fallback_recipients:
        return False

    current_recipients = resolve_email_recipients(action, matched_item, config)
    if current_recipients == fallback_recipients:
        return False

    retry_at_local = local_now() + timedelta(seconds=config["failure_backoff_seconds"])
    matched_item["email_to"] = ",".join(fallback_recipients)
    matched_item["email_fallback_applied"] = True
    matched_item["scheduled_local"] = retry_at_local.isoformat()
    log_runtime(
        f"email fallback scheduled: {action['name']} -> {matched_item['email_to']} "
        f"(from {', '.join(current_recipients) or 'default'})"
    )
    refresh_daily_estimates(state)
    return True


def block_mpp_service_for_today(
    state: dict[str, Any],
    service_name: str,
    reason: str,
    *,
    source_action_name: str,
) -> None:
    blocked_services = dict(state.get("blocked_mpp_services", {}))
    blocked_services[service_name] = {
        "date_local": local_now().date().isoformat(),
        "blocked_at_utc": utc_now().replace(microsecond=0).isoformat(),
        "reason": reason,
        "source_action": source_action_name,
    }
    state["blocked_mpp_services"] = blocked_services
    log_runtime(f"service blocked for today: {service_name} -> {reason}")


def seed_service_blocks_from_existing_errors(state: dict[str, Any]) -> None:
    today = local_now().date().isoformat()
    blocked_services = dict(state.get("blocked_mpp_services", {}))
    changed = False
    for item in state.get("daily_actions", []):
        service_name = str(item.get("service", "")).strip()
        last_error = str(item.get("last_error", "")).strip()
        if not service_name or not last_error or not is_quota_error(last_error):
            continue
        existing = blocked_services.get(service_name)
        if isinstance(existing, dict) and str(existing.get("date_local", "")) == today:
            continue
        blocked_services[service_name] = {
            "date_local": today,
            "blocked_at_utc": utc_now().replace(microsecond=0).isoformat(),
            "reason": last_error,
            "source_action": item.get("name", service_name),
        }
        changed = True

    if changed:
        state["blocked_mpp_services"] = blocked_services


def permanently_fail_daily_action(
    state: dict[str, Any],
    item: dict[str, Any],
    reason: str,
    *,
    action_name: str,
) -> None:
    if item.get("executed"):
        return

    now_utc = utc_now().replace(microsecond=0).isoformat()
    item["executed"] = True
    item["failed"] = True
    item["failed_reason"] = reason
    item["failed_at_utc"] = now_utc
    state["daily_completed_actions"] = int(state.get("daily_completed_actions", 0)) + 1

    workflow_name = item.get("workflow")
    workflow_instance = item.get("workflow_instance")
    workflow_step = int(item.get("workflow_step") or 0)
    if workflow_name and workflow_instance:
        for related in state.get("daily_actions", []):
            if related.get("executed"):
                continue
            if related.get("workflow") != workflow_name or related.get("workflow_instance") != workflow_instance:
                continue
            if int(related.get("workflow_step") or 0) <= workflow_step:
                continue
            related["executed"] = True
            related["failed"] = True
            related["failed_reason"] = f"skipped because previous workflow step failed: {action_name}"
            related["failed_at_utc"] = now_utc
            state["daily_completed_actions"] = int(state.get("daily_completed_actions", 0)) + 1


def apply_daily_service_blocks(state: dict[str, Any]) -> None:
    blocked_services = get_blocked_mpp_services_for_today(state)
    if not blocked_services:
        return

    changed = False
    for service_name, meta in blocked_services.items():
        reason = str(meta.get("reason", "")).strip() or f"service {service_name} blocked for rest of day"
        source_action = str(meta.get("source_action", service_name))
        for item in state.get("daily_actions", []):
            if item.get("executed") or item.get("service") != service_name:
                continue
            permanently_fail_daily_action(
                state,
                item,
                f"service blocked for rest of day: {service_name}; {reason}",
                action_name=source_action,
            )
            changed = True

    if changed:
        refresh_daily_estimates(state)


def build_daily_slots(config: dict[str, Any], actions: list[AgentAction], current_local_date: date) -> list[str]:
    start_local = datetime.combine(current_local_date, dt_time(config["active_start_hour"], 0), get_timezone())
    end_local = datetime.combine(current_local_date, dt_time(config["active_end_hour"], 0), get_timezone())
    window_seconds = int((end_local - start_local).total_seconds())
    if window_seconds <= 0:
        helper.fatal("invalid active window for tempo agent")

    groups = group_actions_for_slots(actions)
    if not groups:
        return []

    gap_seconds = max(config["workflow_step_gap_seconds"], 60)
    group_count = len(groups)
    segment_size = max(window_seconds // group_count, gap_seconds)
    slots: list[str] = []

    for index, group in enumerate(groups):
        group_duration = max(0, (len(group) - 1) * gap_seconds)
        segment_start = index * segment_size
        segment_end = min(window_seconds - group_duration, ((index + 1) * segment_size) - group_duration - 1)
        if index == group_count - 1:
            segment_end = max(segment_start, window_seconds - group_duration)
        if segment_end < segment_start:
            segment_end = segment_start
        anchor_offset = random.randint(segment_start, segment_end) if segment_end > segment_start else segment_start
        for step_offset in range(len(group)):
            slot_time = start_local + timedelta(seconds=anchor_offset + (step_offset * gap_seconds))
            slots.append(slot_time.isoformat())
    return slots


def ensure_daily_plan(state: dict[str, Any], config: dict[str, Any]) -> None:
    if config.get("manual_only"):
        if state.get("daily_actions"):
            state["daily_local_date"] = ""
            state["daily_target_actions"] = 0
            state["daily_completed_actions"] = 0
            state["daily_estimated_cost_usdc"] = 0.0
            state["payment_daily_estimated_usdc"] = 0.0
            state["daily_budget_cap_usdc"] = config["mpp_daily_max_spend_usdc"]
            state["daily_actions"] = []
            log_runtime("manual-only mode enabled; cleared scheduled daily plan")
        return

    today = local_now().date().isoformat()
    if state.get("daily_local_date") == today and state.get("daily_actions"):
        seed_service_blocks_from_existing_errors(state)
        apply_daily_service_blocks(state)
        refresh_daily_estimates(state)
        return

    actions = build_daily_actions(config, state)
    if not actions:
        helper.fatal(
            "daily plan would be empty. Increase TEMPO_AGENT_DAILY_MAX_SPEND_USDC or reduce workflow costs."
        )
    slots = build_daily_slots(config, actions, local_now().date())
    estimated_daily_cost = estimate_actions_cost_usdc(
        [action for action in actions if action.kind == "mpp"]
    )
    estimated_payment_cost = estimate_actions_cost_usdc(
        [action for action in actions if action.kind == "payment"]
    )
    state["daily_local_date"] = today
    state["daily_target_actions"] = len(actions)
    state["daily_completed_actions"] = 0
    state["daily_estimated_cost_usdc"] = estimated_daily_cost
    state["payment_daily_estimated_usdc"] = estimated_payment_cost
    state["daily_budget_cap_usdc"] = config["mpp_daily_max_spend_usdc"]
    state["daily_actions"] = [
        {
            "kind": action.kind,
            "name": action.name,
            "wallet": action.wallet,
            "estimated_cost_usdc": action.estimated_cost_usdc,
            "amount": action.amount,
            "counterparty": action.counterparty,
            "category": action.category,
            "service": action.service,
            "workflow": action.workflow,
            "workflow_instance": action.workflow_instance,
            "workflow_step": action.workflow_step,
            "workflow_total": action.workflow_total,
            "query": action.query,
            "mpp_input": action.mpp_input,
            "email_subject": action.email_subject,
            "email_text": action.email_text,
            "email_to": action.email_to,
            "objective": action.objective,
            "image_prompt": action.image_prompt,
            "travel_origin": action.travel_origin,
            "travel_destination": action.travel_destination,
            "travel_date": action.travel_date,
            "shopping_query": action.shopping_query,
            "urls": list(action.urls) if action.urls else None,
            "scheduled_local": slots[index],
            "executed": False,
        }
        for index, action in enumerate(actions)
    ]
    log_runtime(
        f"new daily plan created for {today}: {len(actions)} actions / mpp est {estimated_daily_cost:.6f} USDC "
        f"/ payment est {estimated_payment_cost:.6f} USDC "
        f"({', '.join(action['name'] for action in state['daily_actions'])})"
    )
    seed_service_blocks_from_existing_errors(state)
    apply_daily_service_blocks(state)
    refresh_daily_estimates(state)


def get_next_pending_action(state: dict[str, Any]) -> dict[str, Any] | None:
    pending = [item for item in state.get("daily_actions", []) if not item.get("executed")]
    if not pending:
        return None
    pending.sort(key=lambda item: item["scheduled_local"])
    return pending[0]


def update_next_run(state: dict[str, Any]) -> None:
    next_action = get_next_pending_action(state)
    if not next_action:
        state["next_run_local"] = ""
        state["next_run_utc"] = ""
        if state.get("daily_actions"):
            state["next_run_reason"] = "daily plan completed"
        else:
            state["next_run_reason"] = "manual-only mode; no scheduled plan"
        return

    scheduled_local = datetime.fromisoformat(next_action["scheduled_local"])
    scheduled_utc = scheduled_local.astimezone(timezone.utc)
    state["next_run_local"] = scheduled_local.isoformat()
    state["next_run_utc"] = scheduled_utc.isoformat()
    state["next_run_reason"] = f"waiting for {next_action['name']}"


def safe_run_json(command: list[str], env_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    process = subprocess.run(
        command,
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        start_new_session=True,
    )
    if process.returncode != 0:
        message = process.stderr.strip() or process.stdout.strip()
        if not message:
            command_preview = " ".join(command)
            if process.returncode < 0:
                message = (
                    f"process terminated by signal {-process.returncode} "
                    f"with no stdout/stderr: {command_preview}"
                )
            else:
                message = (
                    f"process exited with code {process.returncode} "
                    f"with no stdout/stderr: {command_preview}"
                )
        raise RuntimeError(message)
    try:
        return json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"failed to parse JSON output: {exc}") from exc


class _SafeTemplateValues(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return ""


def render_action_template(value: str, context: dict[str, str]) -> str:
    return value.format_map(_SafeTemplateValues(context)).strip()


def build_workflow_context(state: dict[str, Any], action: dict[str, Any]) -> dict[str, str]:
    context = {
        "wallet": action.get("wallet", ""),
        "workflow": action.get("workflow", ""),
        "workflow_instance": str(action.get("workflow_instance") or ""),
        "workflow_step": str(action.get("workflow_step") or ""),
        "workflow_total": str(action.get("workflow_total") or ""),
        "previous_summary": "",
        "previous_service": "",
        "previous_tx_hash": "",
        "previous_amount": "",
    }
    workflow_name = action.get("workflow")
    workflow_instance = action.get("workflow_instance")
    workflow_step = int(action.get("workflow_step") or 0)
    if not workflow_name or workflow_step <= 1:
        return context

    prior_steps = [
        item
        for item in state.get("daily_actions", [])
        if item.get("workflow") == workflow_name
        and item.get("workflow_instance") == workflow_instance
        and int(item.get("workflow_step") or 0) < workflow_step
        and item.get("executed")
        and item.get("result")
    ]
    if not prior_steps:
        return context

    prior_steps.sort(key=lambda item: int(item.get("workflow_step") or 0))
    previous = prior_steps[-1]["result"]
    context.update(
        {
            "previous_summary": str(previous.get("summary", "")),
            "previous_service": str(previous.get("service", "")),
            "previous_tx_hash": str(previous.get("tx_hash", "")),
            "previous_amount": str(previous.get("amount", "")),
        }
    )
    return context


def build_mpp_env_overrides(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, str]:
    env_overrides = {
        "TEMPO_MPP_MAX_CHARGE": config["mpp_max_charge"],
        "TEMPO_MPP_ALLOWED_CATEGORIES": action["category"],
    }
    if config["allowed_mpp_services"]:
        env_overrides["TEMPO_MPP_ALLOWED_SERVICES"] = ",".join(config["allowed_mpp_services"])

    context = build_workflow_context(state, action)
    text_fields = {
        "query": "TEMPO_MPP_QUERY",
        "mpp_input": "TEMPO_MPP_INPUT",
        "email_subject": "TEMPO_MPP_EMAIL_SUBJECT",
        "email_text": "TEMPO_MPP_EMAIL_TEXT",
        "email_to": "TEMPO_MPP_EMAIL_TO",
        "objective": "TEMPO_MPP_OBJECTIVE",
        "image_prompt": "TEMPO_MPP_IMAGE_PROMPT",
        "travel_origin": "TEMPO_MPP_TRAVEL_ORIGIN",
        "travel_destination": "TEMPO_MPP_TRAVEL_DESTINATION",
        "travel_date": "TEMPO_MPP_TRAVEL_DATE",
        "shopping_query": "TEMPO_MPP_SHOPPING_QUERY",
    }
    for action_key, env_key in text_fields.items():
        raw_value = action.get(action_key)
        if raw_value:
            env_overrides[env_key] = render_action_template(str(raw_value), context)

    raw_urls = action.get("urls")
    if raw_urls:
        rendered_urls = [render_action_template(str(value), context) for value in raw_urls if str(value).strip()]
        if rendered_urls:
            env_overrides["TEMPO_MPP_URLS"] = ",".join(rendered_urls)

    return env_overrides


def build_mpp_log_query(action: dict[str, Any], env_overrides: dict[str, str]) -> str:
    service_name = str(action.get("service", "")).strip()
    if service_name == "allium_wallet_balances":
        wallet_address = (
            os.environ.get("TEMPO_MPP_TARGET_WALLET", "").strip()
            or os.environ.get("TEMPO_DAILY_WALLET_ADDRESS", "").strip()
            or os.environ.get("TEMPO_WALLET_MAIN_ADDRESS", "").strip()
        )
        return f"wallet={wallet_address}"
    query = env_overrides.get("TEMPO_MPP_QUERY", "").strip()
    if query:
        return query
    return FIXED_MPP_SERVICE_QUERIES.get(service_name, "")


def log_mpp_service_event(
    action: dict[str, Any],
    env_overrides: dict[str, str],
    *,
    cost: str,
    result_summary: str,
) -> None:
    append_daily_service_log(
        timestamp=local_now().replace(microsecond=0).isoformat(),
        service=str(action.get("service", "")).strip(),
        query=build_mpp_log_query(action, env_overrides),
        cost=cost,
        result_summary=result_summary,
    )


def execute_payment(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    command = [
        "node",
        str(ROOT / "scripts" / "tempo_payments.mjs"),
        "send-payment",
        "--from-wallet",
        action["wallet"],
        "--token",
        config["payment_token"],
        "--fee-token",
        config["fee_token"],
        "--amount",
        action["amount"],
    ]
    if is_address_target(action["counterparty"]):
        command.extend(["--to-address", action["counterparty"]])
    else:
        command.extend(["--to-wallet", action["counterparty"]])
    result = safe_run_json(command)
    append_manual_tracker(
        wallet_label=action["wallet"],
        wallet_address=result["fromAddress"],
        category="payment",
        step=f"{result['amount']} {result['token']} an {result['toAddress']} gesendet",
        status="done",
        tx_hash=result["txHash"],
        proof=result["explorerUrl"],
        token=result["token"],
        amount=result["amount"],
        estimated_cost_usd="",
        official_surface="tempo-agent payment",
        notes=f"Agent action {action['name']}; from {result['fromWallet']} to {result['toWallet']}",
    )
    state["last_payment_recipient"] = action["counterparty"]
    log_runtime(
        f"payment completed: {result['amount']} {result['token']} {result['fromWallet']}->{result['toWallet']} ({result['txHash']})"
    )
    return {
        "name": action["name"],
        "type": "payment",
        "tx_hash": result["txHash"],
        "amount": result["amount"],
    }


def execute_mpp(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    env_overrides = build_mpp_env_overrides(action, config, state)

    command = [
        "node",
        str(MPP_SCRIPT_PATH),
        "pay",
        "--wallet",
        action["wallet"],
        "--category",
        action["category"],
    ]
    if action.get("service"):
        command.extend(["--service-name", action["service"]])

    result = safe_run_json(
        command,
        env_overrides=env_overrides,
    )
    step_label = f"MPP {result['service']} ({result['category']}) genutzt"
    note_parts = [f"Agent action {action['name']}"]
    if action.get("workflow"):
        workflow_step = action.get("workflow_step")
        workflow_total = action.get("workflow_total")
        step_label += f" [workflow {action['workflow']} {workflow_step}/{workflow_total}]"
        note_parts.append(f"workflow {action['workflow']} step {workflow_step}/{workflow_total}")
    append_manual_tracker(
        wallet_label=action["wallet"],
        wallet_address=result["walletAddress"],
        category="mpp",
        step=step_label,
        status="done",
        tx_hash=result["txHash"],
        proof=result["explorerUrl"],
        service=result["service"],
        token=result["currency"],
        amount=result["amountPaid"],
        estimated_cost_usd=result["amountPaid"],
        official_surface="mpp.dev",
        notes="; ".join(note_parts) + f"; summary: {result['resultSummary']}",
    )
    log_mpp_service_event(
        action,
        env_overrides,
        cost=str(result["amountPaid"]),
        result_summary=str(result["resultSummary"]),
    )
    log_runtime(
        f"mpp completed: {result['service']} {result['amountPaid']} {result['currency']} ({result['txHash']})"
    )
    return {
        "name": action["name"],
        "type": "mpp",
        "tx_hash": result["txHash"],
        "amount": result["amountPaid"],
        "service": result["service"],
        "category": result["category"],
        "summary": result["resultSummary"],
    }


def execute_action(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if action["kind"] == "payment":
        return execute_payment(action, config, state)
    if action["kind"] == "mpp":
        return execute_mpp(action, config, state)
    raise RuntimeError(f"unknown action kind {action['kind']}")


def find_matching_daily_action(state: dict[str, Any], action: dict[str, Any]) -> dict[str, Any] | None:
    for item in state.get("daily_actions", []):
        if item.get("executed"):
            continue
        if item["name"] == action["name"]:
            return item

    for item in state.get("daily_actions", []):
        if item.get("executed") or item["kind"] != action["kind"]:
            continue
        if action["kind"] == "payment" and item.get("counterparty") == action.get("counterparty"):
            return item
        if action["kind"] == "mpp":
            if item.get("workflow") and item.get("workflow") == action.get("workflow"):
                if item.get("workflow_instance") == action.get("workflow_instance") and item.get("workflow_step") == action.get("workflow_step"):
                    return item
            if item.get("service") == action.get("service") and item.get("category") == action.get("category"):
                return item
            if item.get("category") == action.get("category"):
                return item
    return None


def mark_action_success(
    state: dict[str, Any],
    action: dict[str, Any],
    result: dict[str, Any],
    *,
    count_towards_daily: bool = True,
) -> None:
    matched_item = find_matching_daily_action(state, action) if count_towards_daily else None
    if matched_item is not None:
        matched_item["executed"] = True
        matched_item["executed_at_utc"] = utc_now().replace(microsecond=0).isoformat()
        matched_item["result"] = result
        state["daily_completed_actions"] = int(state.get("daily_completed_actions", 0)) + 1
    else:
        extra_results = list(state.get("extra_results", []))
        extra_results.append(result)
        state["extra_results"] = extra_results[-MAX_RECENT_RESULTS:]

    state["last_action_name"] = result["name"]
    state["last_action_utc"] = utc_now().replace(microsecond=0).isoformat()
    recent_results = list(state.get("recent_results", []))
    recent_results.append(result)
    state["recent_results"] = recent_results[-MAX_RECENT_RESULTS:]
    recent_actions = list(state.get("recent_actions", []))
    recent_actions.append(result["name"])
    state["recent_actions"] = recent_actions[-MAX_RECENT_RESULTS:]
    state["last_error"] = ""
    state["last_error_utc"] = ""
    refresh_daily_estimates(state)


def mark_action_failure(state: dict[str, Any], action: dict[str, Any], error: str, config: dict[str, Any]) -> None:
    state["last_error"] = error
    state["last_error_utc"] = utc_now().replace(microsecond=0).isoformat()
    matched_item = find_matching_daily_action(state, action)
    if matched_item is None:
        log_runtime(f"action failed without matching state item: {action['name']} -> {error}")
        return

    retry_count = int(matched_item.get("retry_count", 0)) + 1
    matched_item["retry_count"] = retry_count
    matched_item["last_error"] = error
    matched_item["last_error_utc"] = utc_now().replace(microsecond=0).isoformat()

    service_name = str(action.get("service", "")).strip()
    if service_name and is_quota_error(error):
        block_mpp_service_for_today(
            state,
            service_name,
            error,
            source_action_name=action["name"],
        )
        permanently_fail_daily_action(
            state,
            matched_item,
            f"provider quota for {service_name}: {error}",
            action_name=action["name"],
        )
        apply_daily_service_blocks(state)
        refresh_daily_estimates(state)
        return

    if apply_email_fallback_if_needed(state, action, matched_item, error, config):
        return

    if retry_count >= config["max_retries_per_action"]:
        permanently_fail_daily_action(state, matched_item, error, action_name=action["name"])
        log_runtime(
            f"action failed permanently: {action['name']} -> {error}; "
            f"marked failed after {retry_count} attempts"
        )
        refresh_daily_estimates(state)
        return

    retry_at_local = local_now() + timedelta(seconds=config["failure_backoff_seconds"])
    matched_item["scheduled_local"] = retry_at_local.isoformat()
    refresh_daily_estimates(state)
    log_runtime(
        f"action failed: {action['name']} -> {error}; retry {retry_count}/{config['max_retries_per_action']} "
        f"at {matched_item['scheduled_local']}"
    )


def run_action_cycle(state: dict[str, Any], config: dict[str, Any]) -> bool:
    ensure_daily_plan(state, config)
    action = get_next_pending_action(state)
    update_next_run(state)
    if not action:
        return False

    scheduled_local = datetime.fromisoformat(action["scheduled_local"])
    if local_now() < scheduled_local:
        return False

    log_runtime(f"executing action {action['name']}")
    try:
        result = execute_action(action, config, state)
    except Exception as exc:
        mark_action_failure(state, action, str(exc), config)
        update_next_run(state)
        return False

    mark_action_success(state, action, result)
    update_next_run(state)
    return True


def print_status(state: dict[str, Any], config: dict[str, Any]) -> None:
    ensure_daily_plan(state, config)
    update_next_run(state)
    payload = {
        "signer_wallet": config["signer_wallet"],
        "recipient_wallets": list(config["recipient_wallets"]),
        "payment_enabled": config["payment_enabled"],
        "mpp_enabled": config["mpp_enabled"],
        "payment_token": config["payment_token"],
        "fee_token": config["fee_token"],
        "mpp_categories": list(config["allowed_mpp_categories"]),
        "mpp_allowed_services": list(config["allowed_mpp_services"]),
        "mpp_workflows": list(config["mpp_workflows"]),
        "mpp_max_charge": config["mpp_max_charge"],
        "failure_backoff_seconds": config["failure_backoff_seconds"],
        "max_retries_per_action": config["max_retries_per_action"],
        "daily_budget_cap_usdc": state.get("daily_budget_cap_usdc", config["mpp_daily_max_spend_usdc"]),
        "daily_estimated_cost_usdc": state.get("daily_estimated_cost_usdc", 0),
        "payment_daily_estimated_usdc": state.get("payment_daily_estimated_usdc", 0),
        "observed_service_costs": state.get("observed_service_costs", {}),
        "service_failure_counts": get_service_failure_counts(state),
        "blocked_mpp_services": get_blocked_mpp_services_for_today(state),
        "daily_local_date": state.get("daily_local_date", ""),
        "daily_target_actions": state.get("daily_target_actions", 0),
        "daily_completed_actions": state.get("daily_completed_actions", 0),
        "next_run_local": state.get("next_run_local", ""),
        "next_run_utc": state.get("next_run_utc", ""),
        "next_run_reason": state.get("next_run_reason", ""),
        "last_action_name": state.get("last_action_name", ""),
        "last_action_utc": state.get("last_action_utc", ""),
        "last_error": state.get("last_error", ""),
        "last_error_utc": state.get("last_error_utc", ""),
        "daily_actions": state.get("daily_actions", []),
        "recent_results": state.get("recent_results", []),
        "extra_results": state.get("extra_results", []),
    }
    print(json.dumps(payload, indent=2))


def dry_run_payment(action: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    from_address = helper.get_env_wallet_address(action["wallet"])
    if is_address_target(action["counterparty"]):
        to_address = str(action["counterparty"]).lower()
        to_wallet = None
    else:
        to_address = helper.get_env_wallet_address(action["counterparty"])
        to_wallet = action["counterparty"]

    return {
        "name": action["name"],
        "type": "payment_dry_run",
        "from_wallet": action["wallet"],
        "from_address": from_address,
        "to_wallet": to_wallet,
        "to_address": to_address,
        "amount": action["amount"],
        "token": config["payment_token"],
        "fee_token": config["fee_token"],
        "summary": "dry-run only; no on-chain transfer submitted",
    }


def dry_run_mpp(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    env_overrides = build_mpp_env_overrides(action, config, state)
    command = [
        "node",
        str(MPP_SCRIPT_PATH),
        "quote",
        "--category",
        action["category"],
    ]
    if action.get("service"):
        command.extend(["--service-name", action["service"]])

    result = safe_run_json(command, env_overrides=env_overrides)
    summary = (
        f"dry-run quote for {result['service']} -> {result['amountQuoted']} "
        f"{result['currency']} to {result['recipient']}"
    )
    log_mpp_service_event(
        action,
        env_overrides,
        cost=str(result["amountQuoted"]),
        result_summary=summary,
    )
    return {
        "name": action["name"],
        "type": "mpp_dry_run",
        "service": result["service"],
        "category": result["category"],
        "amount": result["amountQuoted"],
        "currency": result["currency"],
        "recipient": result["recipient"],
        "challenge_id": result["challengeId"],
        "summary": summary,
    }


def dry_run_action(action: dict[str, Any], config: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if action["kind"] == "payment":
        return dry_run_payment(action, config)
    if action["kind"] == "mpp":
        return dry_run_mpp(action, config, state)
    raise RuntimeError(f"unknown action kind {action['kind']}")


def build_manual_batch_actions(
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    include_payment: bool,
    mpp_repeats: int,
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    batch_id = int(time.time())

    if include_payment:
        recipient = choose_recipient(config["signer_wallet"], config["recipient_wallets"], state)
        actions.append(
            {
                "kind": "payment",
                "name": f"manual_batch_payment_{config['signer_wallet']}_to_{recipient}_{batch_id}",
                "wallet": config["signer_wallet"],
                "counterparty": recipient,
                "amount": pick_payment_amount(),
            }
        )

    ordered_services = tuple(config.get("mpp_service_rotation") or config.get("allowed_mpp_services") or tuple())
    if not ordered_services:
        helper.fatal("No MPP services configured for manual batch mode")

    for repeat_index in range(1, mpp_repeats + 1):
        for service_name in ordered_services:
            actions.append(
                {
                    "kind": "mpp",
                    "name": f"manual_batch_mpp_{config['signer_wallet']}_{service_name}_{repeat_index}_{batch_id}",
                    "wallet": config["signer_wallet"],
                    "category": "research",
                    "service": service_name,
                }
            )
    return actions


def choose_batch_delay_seconds(min_seconds: int, max_seconds: int) -> int:
    if min_seconds < 0 or max_seconds < 0 or min_seconds > max_seconds:
        helper.fatal("Invalid batch delay range")
    if min_seconds == max_seconds:
        return min_seconds
    return random.randint(min_seconds, max_seconds)


def command_run_batch(args: argparse.Namespace) -> int:
    helper.load_dotenv()
    state = load_state()
    config = get_config()

    actions = build_manual_batch_actions(
        config,
        state,
        include_payment=not args.skip_payment,
        mpp_repeats=args.mpp_repeats,
    )

    results: list[dict[str, Any]] = []
    for index, action in enumerate(actions):
        if index > 0:
            delay_seconds = choose_batch_delay_seconds(args.delay_min_seconds, args.delay_max_seconds)
            delay_info = {
                "type": "delay",
                "seconds": delay_seconds,
                "between": [actions[index - 1]["name"], action["name"]],
            }
            results.append(delay_info)
            if not args.dry_run:
                log_runtime(
                    f"manual batch waiting {delay_seconds}s before {action['name']}"
                )
                time.sleep(delay_seconds)

        if args.dry_run:
            result = dry_run_action(action, config, state)
        else:
            try:
                result = execute_action(action, config, state)
            except Exception as exc:
                error_result = {
                    "name": action["name"],
                    "type": f"{action['kind']}_error",
                    "error": str(exc),
                }
                results.append(error_result)
                log_runtime(f"manual batch action failed: {action['name']} -> {exc}")
                continue

            mark_action_success(state, action, result)
            update_next_run(state)
            save_state(state)
        results.append(result)

    if not args.dry_run:
        save_state(state)

    summary = {
        "mode": "spaced" if args.delay_max_seconds > 0 else "burst",
        "mpp_repeats": args.mpp_repeats,
        "include_payment": not args.skip_payment,
        "delay_min_seconds": args.delay_min_seconds,
        "delay_max_seconds": args.delay_max_seconds,
        "average_delay_seconds": (args.delay_min_seconds + args.delay_max_seconds) / 2,
        "results": results,
    }
    print(json.dumps(summary, indent=2))
    return 0


def command_status(_: argparse.Namespace) -> int:
    helper.load_dotenv()
    state = load_state()
    config = get_config()
    print_status(state, config)
    save_state(state)
    return 0


def command_run_once(_: argparse.Namespace) -> int:
    helper.load_dotenv()
    state = load_state()
    config = get_config()
    changed = run_action_cycle(state, config)
    save_state(state)
    print_status(state, config)
    return 0 if changed else 0


def command_run_now(args: argparse.Namespace) -> int:
    helper.load_dotenv()
    state = load_state()
    config = get_config()

    if args.kind == "payment":
        recipient = args.recipient or choose_recipient(
            config["signer_wallet"], config["recipient_wallets"], state
        )
        action = {
            "kind": "payment",
            "name": f"manual_payment_{config['signer_wallet']}_to_{recipient}_{int(time.time())}",
            "wallet": config["signer_wallet"],
            "counterparty": recipient,
            "amount": args.amount or pick_payment_amount(),
        }
    else:
        category = args.category or random.choice(config["allowed_mpp_categories"])
        action = {
            "kind": "mpp",
            "name": f"manual_mpp_{config['signer_wallet']}_{category}_{int(time.time())}",
            "wallet": config["signer_wallet"],
            "category": category,
            "service": args.service,
        }

    if args.dry_run:
        result = dry_run_action(action, config, state)
    else:
        result = execute_action(action, config, state)
        mark_action_success(state, action, result)
        update_next_run(state)
        save_state(state)
    print(json.dumps(result, indent=2))
    return 0


def command_run_workflow(args: argparse.Namespace) -> int:
    helper.load_dotenv()
    state = load_state()
    config = get_config()

    workflow_name = args.name.strip().lower()
    if workflow_name not in MPP_WORKFLOW_PRESETS:
        helper.fatal(
            f"unknown workflow {workflow_name}. valid workflows: {', '.join(sorted(MPP_WORKFLOW_PRESETS))}"
        )

    instance_index = int(time.time())
    actions = expand_mpp_workflow_actions(config["signer_wallet"], workflow_name, instance_index)
    results: list[dict[str, Any]] = []
    for action in actions:
        action_dict = {
            "kind": action.kind,
            "name": action.name,
            "wallet": action.wallet,
            "category": action.category,
            "service": action.service,
            "workflow": action.workflow,
            "workflow_instance": action.workflow_instance,
            "workflow_step": action.workflow_step,
            "workflow_total": action.workflow_total,
            "query": action.query,
            "mpp_input": action.mpp_input,
            "email_subject": action.email_subject,
            "email_text": action.email_text,
            "email_to": action.email_to,
            "objective": action.objective,
            "image_prompt": action.image_prompt,
            "travel_origin": action.travel_origin,
            "travel_destination": action.travel_destination,
            "travel_date": action.travel_date,
            "shopping_query": action.shopping_query,
            "urls": list(action.urls) if action.urls else None,
        }
        result = execute_mpp(action_dict, config, state)
        mark_action_success(state, action_dict, result, count_towards_daily=False)
        results.append(result)

    update_next_run(state)
    save_state(state)
    print(json.dumps({"workflow": workflow_name, "results": results}, indent=2))
    return 0


def read_lock_pid() -> int | None:
    if not LOCK_PATH.exists():
        return None
    try:
        raw_value = LOCK_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw_value:
        return None
    try:
        return int(raw_value)
    except ValueError:
        return None


def is_process_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Treat an inaccessible PID as live so we do not stomp an active lock.
        return True
    except OSError:
        return False
    return True


def acquire_agent_lock() -> None:
    if not LOCK_PATH.exists():
        LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")
        return

    lock_pid = read_lock_pid()
    if lock_pid is not None and is_process_running(lock_pid):
        helper.fatal(f"lock file exists and process is still running: {LOCK_PATH} (pid {lock_pid})")

    stale_details = f"stale pid {lock_pid}" if lock_pid is not None else "invalid lock contents"
    log_runtime(f"recovering stale lock file: {LOCK_PATH} ({stale_details})")
    LOCK_PATH.unlink(missing_ok=True)
    LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")


def command_run_loop(_: argparse.Namespace) -> int:
    helper.load_dotenv()
    config = get_config()
    if config.get("manual_only"):
        helper.fatal("TEMPO_AGENT_MANUAL_ONLY=true, so run-loop is disabled. Use run-now for manual actions.")

    acquire_agent_lock()
    log_runtime("tempo agent started")
    try:
        startup_delay = config["startup_delay_seconds"]
        if startup_delay > 0:
            log_runtime(f"startup delay {startup_delay}s")
            time.sleep(startup_delay)

        while True:
            if STOP_PATH.exists():
                log_runtime("stop file detected; shutting down")
                STOP_PATH.unlink(missing_ok=True)
                break

            state = load_state()
            run_action_cycle(state, config)
            save_state(state)
            time.sleep(max(config["heartbeat_seconds"], 15))
    finally:
        LOCK_PATH.unlink(missing_ok=True)
        log_runtime("tempo agent stopped")
    return 0


def command_stop(_: argparse.Namespace) -> int:
    STOP_PATH.write_text("stop", encoding="utf-8")
    print(f"stop requested via {STOP_PATH}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Low-cost Tempo agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    status = subparsers.add_parser("status", help="Show tempo agent status")
    status.set_defaults(func=command_status)

    run_once = subparsers.add_parser("run-once", help="Run one due action if scheduled")
    run_once.set_defaults(func=command_run_once)

    run_now = subparsers.add_parser("run-now", help="Run one action immediately")
    run_now.add_argument("--kind", choices=("payment", "mpp"), required=True)
    run_now.add_argument("--amount", help="Payment amount override for --kind payment")
    run_now.add_argument("--recipient", help="Recipient wallet profile for --kind payment")
    run_now.add_argument("--category", help="MPP category override for --kind mpp")
    run_now.add_argument("--service", help="MPP service-name override for --kind mpp")
    run_now.add_argument("--dry-run", action="store_true", help="Preview the action without sending a live transaction")
    run_now.set_defaults(func=command_run_now)

    run_workflow = subparsers.add_parser("run-workflow", help="Run one configured MPP workflow immediately")
    run_workflow.add_argument("--name", required=True, help="Workflow name")
    run_workflow.set_defaults(func=command_run_workflow)

    run_batch = subparsers.add_parser("run-batch", help="Run a manual payment + repeated MPP batch")
    run_batch.add_argument("--mpp-repeats", type=int, default=3, help="How many times to repeat the MPP service rotation")
    run_batch.add_argument(
        "--delay-min-seconds",
        type=int,
        default=900,
        help="Minimum random delay between actions in seconds",
    )
    run_batch.add_argument(
        "--delay-max-seconds",
        type=int,
        default=2700,
        help="Maximum random delay between actions in seconds",
    )
    run_batch.add_argument("--skip-payment", action="store_true", help="Do not include the payment action")
    run_batch.add_argument("--dry-run", action="store_true", help="Preview the batch without sending live transactions")
    run_batch.set_defaults(func=command_run_batch)

    run_loop = subparsers.add_parser("run-loop", help="Run the agent loop continuously")
    run_loop.set_defaults(func=command_run_loop)

    stop = subparsers.add_parser("stop", help="Request the loop to stop")
    stop.set_defaults(func=command_stop)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
