"""Import Telegram Desktop official exports into this tool's output format."""

import json
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import yaml

from exporters.telegram_desktop_json import build_export_root


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


MEDIA_PATH_KEYS = {
    "photo",
    "file",
    "thumbnail",
    "sticker",
    "animation",
}


def load_config():
    """Load config.yaml."""
    config_path = Path("config.yaml")
    if not config_path.exists():
        print("Error: config.yaml not found. Please copy config.example.yaml to config.yaml first.")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_state():
    """Load state.json if it exists."""
    state_path = Path("state.json")
    if not state_path.exists():
        return {}

    with open(state_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state):
    """Save state.json."""
    with open("state.json", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def safe_filename(name):
    """Create a safe filename from chat name."""
    keepcharacters = (" ", ".", "_", "-")
    return "".join(c for c in name if c.isalnum() or c in keepcharacters).strip()


def get_chat_output_dir(output_dir, category, chat_name):
    """Get or create the chat output directory."""
    chat_dir = Path(output_dir) / category / safe_filename(chat_name)
    chat_dir.mkdir(parents=True, exist_ok=True)
    return chat_dir


def load_json(path):
    """Load JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    """Save JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def discover_official_result_files(official_dir):
    """Find supported official Telegram Desktop result.json files."""
    result_files = []

    root_result = official_dir / "result.json"
    if root_result.exists():
        result_files.append(root_result)

    if official_dir.exists():
        for path in sorted(official_dir.glob("ChatExport_*/result.json")):
            result_files.append(path)

    return result_files


def make_posix_relative(path, base_dir):
    """Return a POSIX-style relative path."""
    return path.relative_to(base_dir).as_posix()


def rewrite_media_paths(message, official_result_path, chat_dir):
    """Rewrite official relative media paths so they remain valid after merge."""
    converted = deepcopy(message)
    official_base_dir = official_result_path.parent
    official_base_prefix = make_posix_relative(official_base_dir, chat_dir)

    for key in MEDIA_PATH_KEYS:
        value = converted.get(key)
        if not isinstance(value, str) or not value:
            continue
        if value.startswith(("http://", "https://", "official_export/")):
            continue
        if Path(value).is_absolute():
            continue
        clean_value = value.replace("\\", "/")
        converted[key] = f"{official_base_prefix}/{clean_value}"

    return converted


def merge_messages(existing_messages, imported_messages):
    """Merge messages by id, preserving existing messages first."""
    merged_by_id = {}
    skipped = 0

    for message in existing_messages:
        message_id = message.get("id")
        if message_id is None:
            continue
        merged_by_id[message_id] = message

    for message in imported_messages:
        message_id = message.get("id")
        if message_id is None:
            continue
        if message_id in merged_by_id:
            skipped += 1
            continue
        merged_by_id[message_id] = message

    merged = list(merged_by_id.values())
    merged.sort(key=lambda item: item.get("id", 0))
    return merged, skipped


def resolve_chat_id(chat_config, official_roots):
    """Resolve chat id from official export root or numeric config entity."""
    for root in official_roots:
        chat_id = root.get("id")
        if chat_id is not None:
            return chat_id

    entity = chat_config.get("entity")
    if isinstance(entity, int):
        return entity
    if isinstance(entity, str) and entity.lstrip("-").isdigit():
        return int(entity)
    return None


def update_state_for_chat(state, chat_id, messages):
    """Update state.json for one imported chat."""
    if chat_id is None or not messages:
        return None

    ids = [message.get("id") for message in messages if isinstance(message.get("id"), int)]
    if not ids:
        return None

    state_key = f"chat_{chat_id}"
    max_message_id = max(ids)
    current_last = state.get(state_key, {}).get("last_message_id", 0)
    state[state_key] = {
        "last_message_id": max(current_last, max_message_id),
        "last_sync_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "bootstrapped_from_official_export": True,
    }
    return state_key


def import_chat(chat_config, state, output_dir):
    """Import official exports for one configured chat."""
    name = chat_config["name"]
    category = chat_config["category"]
    chat_dir = get_chat_output_dir(output_dir, category, name)
    official_dir = chat_dir / "official_export"
    official_dir.mkdir(parents=True, exist_ok=True)

    result_files = discover_official_result_files(official_dir)
    result_path = chat_dir / "result.json"

    if not result_files:
        return {
            "chat_name": name,
            "category": category,
            "official_dir": str(official_dir),
            "result_json": str(result_path),
            "official_files": 0,
            "imported_messages": 0,
            "skipped_messages": 0,
            "total_messages": 0,
            "state_key": None,
            "status": "no official result.json found",
        }

    existing_messages = []
    if result_path.exists():
        existing_data = load_json(result_path)
        existing_messages = existing_data.get("messages", [])

    imported_messages = []
    official_roots = []
    for official_result_path in result_files:
        official_data = load_json(official_result_path)
        official_roots.append(official_data)
        for message in official_data.get("messages", []):
            imported_messages.append(rewrite_media_paths(message, official_result_path, chat_dir))

    merged_messages, skipped_messages = merge_messages(existing_messages, imported_messages)
    chat_id = resolve_chat_id(chat_config, official_roots)
    state_key = update_state_for_chat(state, chat_id, merged_messages)
    export_data = build_export_root(name, category, chat_id, merged_messages)
    save_json(result_path, export_data)

    return {
        "chat_name": name,
        "category": category,
        "official_dir": str(official_dir),
        "result_json": str(result_path),
        "official_files": len(result_files),
        "imported_messages": len(imported_messages) - skipped_messages,
        "skipped_messages": skipped_messages,
        "total_messages": len(merged_messages),
        "state_key": state_key,
        "status": "imported",
    }


def main():
    """Import official exports for every configured chat."""
    config = load_config()
    output_dir = config.get("export", {}).get("output_dir", "output")
    chats = config.get("chats", [])
    if not chats:
        print("Error: No chats configured in config.yaml")
        sys.exit(1)

    state = load_state()
    reports = []

    print("\nImporting Telegram Desktop official exports...")
    for chat_config in chats:
        report = import_chat(chat_config, state, output_dir)
        reports.append(report)
        print(
            f"- {report['chat_name']}: {report['status']} | "
            f"official files {report['official_files']} | "
            f"imported {report['imported_messages']} | "
            f"skipped {report['skipped_messages']} | "
            f"total {report['total_messages']}"
        )
        print(f"  official_export: {report['official_dir']}")

    save_state(state)

    report_path = Path("logs") / "official_import_report.json"
    save_json(report_path, {
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "reports": reports,
    })

    print(f"\nState saved: state.json")
    print(f"Report saved: {report_path}")
    print("Done.\n")


if __name__ == "__main__":
    main()
