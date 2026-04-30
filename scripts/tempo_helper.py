#!/usr/bin/env python3
"""Minimal Tempo mainnet helper for balances, payments, swaps, and activity logging."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = ROOT / "activity_log.csv"
ENV_PATH = ROOT / ".env"
NODE_SCRIPT_PATH = ROOT / "scripts" / "tempo_payments.mjs"

RPC_URL = "https://rpc.presto.tempo.xyz"
EXPLORER_URL = "https://explore.mainnet.tempo.xyz"
CHAIN_ID = 4217
REQUEST_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
}

TOKENS = {
    "pathusd": {
        "name": "pathUSD",
        "address": "0x20c0000000000000000000000000000000000000",
        "decimals": 6,
    },
    "usdc.e": {
        "name": "USDC.e",
        "address": "0x20c000000000000000000000b9537d11c60e8b50",
        "decimals": 6,
    },
    "usdt0": {
        "name": "USDT0",
        "address": "0x20c00000000000000000000014f22ca97301eb73",
        "decimals": 6,
    },
    "frxusd": {
        "name": "frxUSD",
        "address": "0x20c0000000000000000000003554d28269e0f3c2",
        "decimals": 6,
    },
    "eurc.e": {
        "name": "EURC.e",
        "address": "0x20c0000000000000000000001621e21f71cf12fb",
        "decimals": 6,
    },
    "cusd": {
        "name": "cUSD",
        "address": "0x20c0000000000000000000000520792dcccccccc",
        "decimals": 6,
    },
    "stcusd": {
        "name": "stcUSD",
        "address": "0x20c0000000000000000000008ee4fcff88888888",
        "decimals": 6,
    },
}

ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
TX_RE = re.compile(r"^0x[a-fA-F0-9]{64}$")
PRIVATE_KEY_RE = re.compile(r"^0x[a-fA-F0-9]{64}$")
BALANCE_OF_SELECTOR = "70a08231"
PROFILE_NAME_RE = re.compile(r"^[a-z][a-z0-9]*$")
PROFILE_ENV_RE = re.compile(
    r"^TEMPO_WALLET_([A-Z][A-Z0-9]*)_(ADDRESS|PRIVATE_KEY|MODE|SIGNING_MODE|LABEL)$"
)
PROFILE_MODE_ALIASES = {
    "root": "root",
    "access": "access_key",
    "access_key": "access_key",
    "recipient": "recipient_only",
    "recipient_only": "recipient_only",
    "address_only": "recipient_only",
    "read_only": "recipient_only",
}


def fatal(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_dotenv() -> None:
    if not ENV_PATH.exists():
        return

    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def normalize_profile_token(wallet_name: str) -> str:
    wallet = wallet_name.strip().lower()
    if not PROFILE_NAME_RE.fullmatch(wallet):
        fatal(
            "invalid wallet profile "
            f"'{wallet_name}'. expected lowercase letters/numbers like a, b, c, d"
        )
    return wallet


def parse_wallet_profiles(raw_value: str) -> tuple[str, ...]:
    profiles: list[str] = []
    for item in raw_value.split(","):
        if not item.strip():
            continue
        profile = normalize_profile_token(item)
        if profile not in profiles:
            profiles.append(profile)
    return tuple(profiles)


def get_wallet_profiles() -> tuple[str, ...]:
    explicit = os.environ.get("TEMPO_WALLET_PROFILES", "").strip()
    if explicit:
        profiles = parse_wallet_profiles(explicit)
        if not profiles:
            fatal("TEMPO_WALLET_PROFILES is set but empty")
        return profiles

    discovered: list[str] = []
    for key in os.environ:
        match = PROFILE_ENV_RE.fullmatch(key)
        if not match:
            continue
        profile = match.group(1).lower()
        if profile not in discovered:
            discovered.append(profile)

    if discovered:
        return tuple(sorted(discovered))
    return tuple()


def normalize_address(address: str) -> str:
    candidate = address.strip().split()[0] if address.strip() else ""
    if not ADDRESS_RE.fullmatch(candidate):
        fatal(f"invalid address: {address}")
    return candidate.lower()


def normalize_tx_hash(tx_hash: str) -> str:
    if not TX_RE.fullmatch(tx_hash):
        fatal(f"invalid tx hash: {tx_hash}")
    return tx_hash.lower()


def normalize_private_key(private_key: str) -> str:
    candidate = private_key.strip().split()[0] if private_key.strip() else ""
    if not PRIVATE_KEY_RE.fullmatch(candidate):
        fatal("invalid private key format; expected 0x-prefixed 32-byte hex")
    return candidate.lower()


def normalize_wallet_name(wallet_name: str) -> str:
    wallet = normalize_profile_token(wallet_name)
    wallet_profiles = get_wallet_profiles()
    if not wallet_profiles:
        fatal(
            "no wallet profiles configured; set TEMPO_WALLET_PROFILES and explicit "
            "TEMPO_WALLET_<PROFILE>_ADDRESS values in .env"
        )
    if wallet not in wallet_profiles:
        valid = ", ".join(wallet_profiles)
        fatal(f"invalid wallet profile '{wallet_name}'. valid profiles: {valid}")
    return wallet


def wallet_env_key(wallet_name: str, field: str) -> str:
    return f"TEMPO_WALLET_{normalize_wallet_name(wallet_name).upper()}_{field}"


def get_default_wallet_name() -> str:
    signing_wallets = get_signing_wallet_profiles()
    default_wallet = signing_wallets[0]
    wallet = os.environ.get("TEMPO_DEFAULT_WALLET", default_wallet).strip() or default_wallet

    normalized = wallet.strip().lower()
    if PROFILE_NAME_RE.fullmatch(normalized) and normalized in signing_wallets:
        return normalized
    return default_wallet


def get_profile_env_value(wallet_name: str, field: str) -> str:
    return os.environ.get(wallet_env_key(wallet_name, field), "").strip()


def get_profile_mode_env_value(wallet_name: str) -> str:
    wallet = normalize_wallet_name(wallet_name)
    upper = wallet.upper()
    for field in ("MODE", "SIGNING_MODE"):
        value = os.environ.get(f"TEMPO_WALLET_{upper}_{field}", "").strip()
        if value:
            return value
    return ""


def normalize_signing_mode(raw_mode: str, has_private_key: bool) -> str:
    if not raw_mode:
        return "root" if has_private_key else "recipient_only"
    key = raw_mode.strip().lower().replace("-", "_").replace(" ", "_")
    if key not in PROFILE_MODE_ALIASES:
        fatal(
            "invalid signing mode "
            f"{raw_mode!r}. valid values: root, access_key, recipient_only"
        )
    return PROFILE_MODE_ALIASES[key]


def get_wallet_profile_config(wallet_name: str) -> dict[str, Any]:
    wallet = normalize_wallet_name(wallet_name)
    address = get_profile_env_value(wallet, "ADDRESS")
    if not address:
        fatal(f"{wallet_env_key(wallet, 'ADDRESS')} is not set in .env or environment")

    private_key = get_profile_env_value(wallet, "PRIVATE_KEY")
    has_private_key = bool(private_key)
    signing_mode = normalize_signing_mode(get_profile_mode_env_value(wallet), has_private_key)

    return {
        "wallet": wallet,
        "address": normalize_address(address),
        "has_private_key": has_private_key,
        "can_sign": has_private_key and signing_mode != "recipient_only",
        "signing_mode": signing_mode,
    }


def get_address_wallet_profiles() -> tuple[str, ...]:
    profiles: list[str] = []
    for wallet in get_wallet_profiles():
        if get_profile_env_value(wallet, "ADDRESS"):
            profiles.append(wallet)
    if profiles:
        return tuple(profiles)
    fatal("no wallet addresses configured; set at least one TEMPO_WALLET_<PROFILE>_ADDRESS")


def get_signing_wallet_profiles() -> tuple[str, ...]:
    profiles: list[str] = []
    for wallet in get_wallet_profiles():
        config = get_wallet_profile_config(wallet)
        if config["can_sign"]:
            profiles.append(wallet)
    if profiles:
        return tuple(profiles)
    fatal(
        "no signing wallet profiles configured; configure an explicit mainnet profile with "
        "a private key or MODE=access_key for at least one wallet"
    )


def get_env_wallet_address(wallet_name: str | None = None) -> str:
    if wallet_name:
        address = get_profile_env_value(wallet_name, "ADDRESS")
        if not address:
            fatal(f"{wallet_env_key(wallet_name, 'ADDRESS')} is not set in .env or environment")
        return normalize_address(address)

    default_wallet = get_default_wallet_name()
    default_address = get_profile_env_value(default_wallet, "ADDRESS")
    if default_address:
        return normalize_address(default_address)

    legacy_address = os.environ.get("TEMPO_WALLET_ADDRESS", "").strip()
    if legacy_address:
        return normalize_address(legacy_address)

    fatal(
        "no wallet address configured; set "
        f"{wallet_env_key(default_wallet, 'ADDRESS')} or TEMPO_WALLET_ADDRESS"
    )


def get_env_private_key(wallet_name: str | None = None) -> str:
    if wallet_name:
        private_key = get_profile_env_value(wallet_name, "PRIVATE_KEY")
        if not private_key:
            fatal(f"{wallet_env_key(wallet_name, 'PRIVATE_KEY')} is not set in .env or environment")
        return normalize_private_key(private_key)

    default_wallet = get_default_wallet_name()
    default_private_key = get_profile_env_value(default_wallet, "PRIVATE_KEY")
    if default_private_key:
        return normalize_private_key(default_private_key)

    legacy_private_key = os.environ.get("TEMPO_WALLET_PRIVATE_KEY", "").strip()
    if legacy_private_key:
        return normalize_private_key(legacy_private_key)

    fatal(
        "no wallet private key configured; set "
        f"{wallet_env_key(default_wallet, 'PRIVATE_KEY')} or TEMPO_WALLET_PRIVATE_KEY"
    )


def resolve_address(address: str | None, wallet_name: str | None) -> str:
    if address:
        return normalize_address(address)
    return get_env_wallet_address(wallet_name)


def json_rpc(method: str, params: list[Any]) -> Any:
    payload = json.dumps(
        {
            "id": 1,
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        RPC_URL,
        data=payload,
        headers=REQUEST_HEADERS,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        fatal(f"rpc http {exc.code}: {body}")
    except urllib.error.URLError as exc:
        fatal(f"rpc request failed: {exc.reason}")

    if "error" in result:
        fatal(f"rpc error from {method}: {result['error']}")
    return result["result"]


def http_post_json(url: str, payload: dict[str, Any]) -> Any:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers=REQUEST_HEADERS,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
            if not raw:
                return {}
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"http {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(str(exc.reason)) from exc


def format_units(value: int, decimals: int) -> str:
    scale = 10**decimals
    whole = value // scale
    fraction = value % scale
    if fraction == 0:
        return str(whole)
    fraction_str = f"{fraction:0{decimals}d}".rstrip("0")
    return f"{whole}.{fraction_str}"


def token_by_name(name: str) -> dict[str, Any]:
    key = name.strip().lower()
    if key not in TOKENS:
        valid = ", ".join(sorted(token["name"] for token in TOKENS.values()))
        fatal(f"unknown token '{name}'. valid tokens: {valid}")
    return TOKENS[key]


def balance_of(address: str, token_address: str) -> int:
    call_data = "0x" + BALANCE_OF_SELECTOR + address[2:].rjust(64, "0")
    result = json_rpc(
        "eth_call",
        [
            {"to": token_address, "data": call_data},
            "latest",
        ],
    )
    return int(result, 16)


def ensure_log_exists() -> None:
    if LOG_PATH.exists():
        return
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "date_utc",
                "wallet",
                "step",
                "status",
                "tx_hash",
                "fee_token",
                "token",
                "amount",
                "proof",
                "notes",
            ]
        )


def command_rpc_info(_: argparse.Namespace) -> int:
    chain_id = int(json_rpc("eth_chainId", []), 16)
    block_number = int(json_rpc("eth_blockNumber", []), 16)
    print(f"network: Tempo Mainnet (Presto)")
    print(f"chain_id: {chain_id}")
    print(f"expected_chain_id: {CHAIN_ID}")
    print(f"rpc_url: {RPC_URL}")
    print(f"explorer: {EXPLORER_URL}")
    print(f"latest_block: {block_number}")
    if chain_id != CHAIN_ID:
        return 2
    return 0



def command_balances(args: argparse.Namespace) -> int:
    address = resolve_address(args.address, args.wallet)
    token_names = args.tokens or [token["name"] for token in TOKENS.values()]
    print(f"wallet: {address}")
    for token_name in token_names:
        token = token_by_name(token_name)
        raw_balance = balance_of(address, token["address"])
        balance = format_units(raw_balance, token["decimals"])
        print(
            f"{token['name']}: {balance} "
            f"(raw={raw_balance}, token={token['address']})"
        )
    return 0


def command_show_env(args: argparse.Namespace) -> int:
    show_address = args.address or not args.private_key
    wallets = [args.wallet] if args.wallet else list(get_wallet_profiles())

    print(f"TEMPO_DEFAULT_WALLET={get_default_wallet_name()}")
    print(f"TEMPO_WALLET_PROFILES={','.join(get_wallet_profiles())}")
    for wallet in wallets:
        prefix = wallet_env_key(wallet, "ADDRESS").rsplit("_", 1)[0]
        config = get_wallet_profile_config(wallet)
        print(f"{prefix}_MODE={config['signing_mode']}")
        print(f"{prefix}_CAN_SIGN={'yes' if config['can_sign'] else 'no'}")
        if show_address:
            address = get_profile_env_value(wallet, "ADDRESS")
            if address:
                print(f"{prefix}_ADDRESS={normalize_address(address)}")
            else:
                print(f"{prefix}_ADDRESS is not set")

        if args.private_key:
            private_key = get_profile_env_value(wallet, "PRIVATE_KEY")
            if private_key:
                normalized = normalize_private_key(private_key)
                masked = f"{normalized[:6]}...{normalized[-4:]}"
                print(f"{prefix}_PRIVATE_KEY={masked}")
            else:
                print(f"{prefix}_PRIVATE_KEY is not set")

    legacy_address = os.environ.get("TEMPO_WALLET_ADDRESS", "").strip()
    if legacy_address:
        print(f"TEMPO_WALLET_ADDRESS={normalize_address(legacy_address)}")
    return 0


def command_log(args: argparse.Namespace) -> int:
    wallet = normalize_address(args.wallet)
    tx_hash = normalize_tx_hash(args.tx_hash) if args.tx_hash else ""
    ensure_log_exists()
    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with LOG_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                timestamp,
                wallet,
                args.step,
                args.status,
                tx_hash,
                args.fee_token,
                args.token,
                args.amount,
                args.proof,
                args.notes,
            ]
        )

    print(f"logged: {args.step}")
    print(f"log_file: {LOG_PATH}")
    return 0


def run_node_script(script_path: str, arguments: list[str]) -> dict[str, Any]:
    process = subprocess.run(
        ["node", script_path, *arguments],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        message = process.stderr.strip() or process.stdout.strip() or "unknown node error"
        fatal(message)

    try:
        return json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        fatal(f"failed to parse node output: {exc}")


def run_node_command(arguments: list[str]) -> dict[str, Any]:
    if not NODE_SCRIPT_PATH.exists():
        fatal(f"missing node script: {NODE_SCRIPT_PATH}")

    process = subprocess.run(
        ["node", str(NODE_SCRIPT_PATH), *arguments],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        message = process.stderr.strip() or process.stdout.strip() or "unknown node error"
        fatal(message)

    try:
        return json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        fatal(f"failed to parse node output: {exc}")


def command_set_fee_token(args: argparse.Namespace) -> int:
    result = run_node_command(
        [
            "set-fee-token",
            "--wallet",
            args.wallet,
            "--token",
            args.token,
        ]
    )
    print(json.dumps(result, indent=2))

    if args.log:
        ensure_log_exists()
        namespace = argparse.Namespace(
            wallet=result["walletAddress"],
            step=f"Set fee token to {result['token']}",
            status="done",
            tx_hash=result["txHash"],
            fee_token=result["token"],
            token="",
            amount="",
            proof=result["explorerUrl"],
            notes=f"Wallet profile {result['wallet']}",
        )
        command_log(namespace)
    return 0


def command_access_key_status(args: argparse.Namespace) -> int:
    result = run_node_command(
        [
            "access-key-status",
            "--wallet",
            args.wallet,
        ]
    )
    print(json.dumps(result, indent=2))
    return 0


def command_send_payment(args: argparse.Namespace) -> int:
    arguments = [
        "send-payment",
        "--from-wallet",
        args.from_wallet,
        "--token",
        args.token,
        "--fee-token",
        args.fee_token,
        "--amount",
        args.amount,
    ]
    if args.to_wallet:
        arguments.extend(["--to-wallet", args.to_wallet])
    if args.to_address:
        arguments.extend(["--to-address", args.to_address])

    result = run_node_command(arguments)
    print(json.dumps(result, indent=2))

    if args.log:
        ensure_log_exists()
        namespace = argparse.Namespace(
            wallet=result["fromAddress"],
            step=f"Send {result['amount']} {result['token']} to {result['toAddress']}",
            status="done",
            tx_hash=result["txHash"],
            fee_token=result["feeToken"],
            token=result["token"],
            amount=result["amount"],
            proof=result["explorerUrl"],
            notes=(
                f"From wallet {result['fromWallet']}"
                + (f" to wallet {result['toWallet']}" if result["toWallet"] else "")
            ),
        )
        command_log(namespace)
    return 0


def command_get_sell_quote(args: argparse.Namespace) -> int:
    result = run_node_command(
        [
            "get-sell-quote",
            "--wallet",
            args.wallet,
            "--token-in",
            args.token_in,
            "--token-out",
            args.token_out,
            "--amount",
            args.amount,
        ]
    )
    print(json.dumps(result, indent=2))
    return 0


def command_scan_dex_routes(args: argparse.Namespace) -> int:
    arguments = [
        "scan-dex-routes",
        "--wallet",
        args.wallet,
        "--amount",
        args.amount,
    ]
    if args.tokens:
        arguments.extend(["--tokens", ",".join(args.tokens)])

    result = run_node_command(arguments)
    print(json.dumps(result, indent=2))
    return 0


def command_swap_sell(args: argparse.Namespace) -> int:
    result = run_node_command(
        [
            "swap-sell",
            "--wallet",
            args.wallet,
            "--token-in",
            args.token_in,
            "--token-out",
            args.token_out,
            "--fee-token",
            args.fee_token,
            "--amount",
            args.amount,
            "--slippage-bps",
            str(args.slippage_bps),
        ]
    )
    print(json.dumps(result, indent=2))

    if args.log:
        ensure_log_exists()
        approval_log = argparse.Namespace(
            wallet=result["walletAddress"],
            step=f"Approve {result['amountIn']} {result['tokenIn']} for DEX sell",
            status="done",
            tx_hash=result["approvalTxHash"],
            fee_token=result["feeToken"],
            token=result["tokenIn"],
            amount=result["amountIn"],
            proof=result["approvalExplorerUrl"],
            notes=(
                f"Wallet profile {result['wallet']}; tokenOut {result['tokenOut']}; "
                f"quotedOut {result['quotedAmountOut']}"
            ),
        )
        command_log(approval_log)

        swap_log = argparse.Namespace(
            wallet=result["walletAddress"],
            step=(
                f"Swap-sell {result['amountIn']} {result['tokenIn']} "
                f"for {result['tokenOut']}"
            ),
            status="done",
            tx_hash=result["swapTxHash"],
            fee_token=result["feeToken"],
            token=f"{result['tokenIn']}->{result['tokenOut']}",
            amount=result["amountIn"],
            proof=result["swapExplorerUrl"],
            notes=(
                f"Wallet profile {result['wallet']}; quotedOut {result['quotedAmountOut']}; "
                f"minOut {result['minAmountOut']}; netOutDelta {result['balanceDeltas']['tokenOut']['delta']}"
            ),
        )
        command_log(swap_log)
    return 0


def build_parser() -> argparse.ArgumentParser:
    wallet_profiles = get_wallet_profiles()
    address_wallet_profiles = get_address_wallet_profiles()
    signing_wallet_profiles = get_signing_wallet_profiles()
    parser = argparse.ArgumentParser(description="Tempo farming helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    rpc_info = subparsers.add_parser("rpc-info", help="Show basic network info")
    rpc_info.set_defaults(func=command_rpc_info)

    balances = subparsers.add_parser("balances", help="Show supported token balances")
    balances.add_argument("--address", help="Wallet address; overrides any wallet profile")
    balances.add_argument(
        "--wallet",
        choices=address_wallet_profiles,
        help="Wallet profile from .env, e.g. a or c",
    )
    balances.add_argument(
        "--tokens",
        nargs="*",
        help="Optional subset of tokens, e.g. USDC.e USDT0",
    )
    balances.set_defaults(func=command_balances)

    show_env = subparsers.add_parser("show-env", help="Verify wallet env values without exposing secrets")
    show_env.add_argument(
        "--wallet",
        choices=wallet_profiles,
        help="Show only one wallet profile; defaults to all configured profiles",
    )
    show_env.add_argument("--address", action="store_true", help="Show the configured wallet address")
    show_env.add_argument("--private-key", action="store_true", help="Show a masked private key preview")
    show_env.set_defaults(func=command_show_env)

    log_cmd = subparsers.add_parser("log", help="Append a farming activity row")
    log_cmd.add_argument("--wallet", required=True, help="Wallet address")
    log_cmd.add_argument("--step", required=True, help="Activity name")
    log_cmd.add_argument("--status", required=True, help="Status, e.g. done")
    log_cmd.add_argument("--tx-hash", help="Transaction hash")
    log_cmd.add_argument("--fee-token", default="", help="Fee token used")
    log_cmd.add_argument("--token", default="", help="Primary token used")
    log_cmd.add_argument("--amount", default="", help="Human-readable amount")
    log_cmd.add_argument("--proof", default="", help="Screenshot path or explorer URL")
    log_cmd.add_argument("--notes", default="", help="Freeform notes")
    log_cmd.set_defaults(func=command_log)

    set_fee_token = subparsers.add_parser(
        "set-fee-token",
        help="Set the default fee token for a configured wallet profile via viem/tempo",
    )
    set_fee_token.add_argument("--wallet", choices=signing_wallet_profiles, required=True)
    set_fee_token.add_argument("--token", required=True, help="Token name, e.g. USDC.e")
    set_fee_token.add_argument(
        "--log",
        action="store_true",
        help="Append a success row to activity_log.csv",
    )
    set_fee_token.set_defaults(func=command_set_fee_token)

    access_key_status = subparsers.add_parser(
        "access-key-status",
        help="Show access-key metadata for a wallet.tempo.xyz automation profile",
    )
    access_key_status.add_argument("--wallet", choices=signing_wallet_profiles, required=True)
    access_key_status.set_defaults(func=command_access_key_status)

    send_payment = subparsers.add_parser(
        "send-payment",
        help="Send a Tempo mainnet payment via viem/tempo",
    )
    send_payment.add_argument(
        "--from-wallet",
        choices=signing_wallet_profiles,
        required=True,
        help="Sending wallet profile",
    )
    send_payment.add_argument(
        "--to-wallet",
        choices=address_wallet_profiles,
        help="Recipient wallet profile",
    )
    send_payment.add_argument(
        "--to-address",
        help="Recipient wallet address if not using --to-wallet",
    )
    send_payment.add_argument("--token", required=True, help="Token to transfer, e.g. USDC.e")
    send_payment.add_argument("--fee-token", required=True, help="Fee token, e.g. USDC.e")
    send_payment.add_argument("--amount", required=True, help="Human-readable amount, e.g. 100")
    send_payment.add_argument(
        "--log",
        action="store_true",
        help="Append a success row to activity_log.csv",
    )
    send_payment.set_defaults(func=command_send_payment)

    get_sell_quote = subparsers.add_parser(
        "get-sell-quote",
        help="Get a Tempo DEX quote for selling one stablecoin into another",
    )
    get_sell_quote.add_argument("--wallet", choices=signing_wallet_profiles, required=True)
    get_sell_quote.add_argument("--token-in", required=True, help="Input token, e.g. USDC.e")
    get_sell_quote.add_argument("--token-out", required=True, help="Output token, e.g. USDT0")
    get_sell_quote.add_argument("--amount", required=True, help="Human-readable amount, e.g. 10")
    get_sell_quote.set_defaults(func=command_get_sell_quote)

    scan_dex_routes = subparsers.add_parser(
        "scan-dex-routes",
        help="Scan quotable Tempo DEX routes for a small test amount",
    )
    scan_dex_routes.add_argument("--wallet", choices=signing_wallet_profiles, required=True)
    scan_dex_routes.add_argument("--amount", required=True, help="Human-readable test amount, e.g. 0.10")
    scan_dex_routes.add_argument(
        "--tokens",
        nargs="*",
        help="Optional subset of tokens to scan, e.g. USDC.e pathUSD USDT0",
    )
    scan_dex_routes.set_defaults(func=command_scan_dex_routes)

    swap_sell = subparsers.add_parser(
        "swap-sell",
        help="Approve and execute a Tempo DEX exact-input sell swap",
    )
    swap_sell.add_argument("--wallet", choices=signing_wallet_profiles, required=True)
    swap_sell.add_argument("--token-in", required=True, help="Input token, e.g. USDC.e")
    swap_sell.add_argument("--token-out", required=True, help="Output token, e.g. USDT0")
    swap_sell.add_argument("--fee-token", required=True, help="Fee token, e.g. USDC.e")
    swap_sell.add_argument("--amount", required=True, help="Human-readable amount, e.g. 10")
    swap_sell.add_argument(
        "--slippage-bps",
        type=int,
        default=50,
        help="Slippage tolerance in basis points, default 50",
    )
    swap_sell.add_argument(
        "--log",
        action="store_true",
        help="Append approval and swap success rows to activity_log.csv",
    )
    swap_sell.set_defaults(func=command_swap_sell)

    return parser


def main() -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
