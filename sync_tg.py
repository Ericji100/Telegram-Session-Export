"""Telegram chat export tool - main sync program."""

import os
import sys
import json
import yaml
import asyncio
import time
from copy import deepcopy
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from tqdm import tqdm

# Import exporters
sys.path.insert(0, str(Path(__file__).parent))
from exporters.telegram_desktop_json import build_export_root, convert_message, get_media_info


def load_config():
    """Load configuration from config.yaml."""
    config_path = Path("config.yaml")
    if not config_path.exists():
        print("Error: config.yaml not found. Please copy config.example.yaml to config.yaml and edit it.")
        sys.exit(1)
    
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_state():
    """Load or initialize state.json."""
    state_path = Path("state.json")
    if state_path.exists():
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state):
    """Save state to state.json."""
    with open("state.json", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def write_json(path, data):
    """Write JSON data and create parent directories if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def safe_filename(name):
    """Create a safe filename from chat name."""
    keepcharacters = (' ', '.', '_', '-')
    return "".join(c for c in name if c.isalnum() or c in keepcharacters).strip()


def get_chat_output_dir(output_dir, category, chat_name):
    """Get or create the output directory for a chat."""
    safe_name = safe_filename(chat_name)
    chat_dir = Path(output_dir) / category / safe_name
    chat_dir.mkdir(parents=True, exist_ok=True)
    return chat_dir


def get_local_timezone():
    """Return Asia/Taipei timezone, with a Windows-safe UTC+8 fallback."""
    try:
        return ZoneInfo("Asia/Taipei")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=8), name="Asia/Taipei")


def local_now():
    """Return current Asia/Taipei time."""
    return datetime.now(get_local_timezone())


def format_elapsed(start_time):
    """Format elapsed time as HH:MM:SS."""
    elapsed = int(time.monotonic() - start_time)
    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def format_progress(scanned_count, total_estimate):
    """Format progress percentage from scanned count and estimated total."""
    if not total_estimate:
        return "N/A"
    percent = min(100.0, (scanned_count / total_estimate) * 100)
    return f"{percent:.1f}%"


def print_progress(start_time, scanned_count, total_estimate, skipped_count, new_count, media_count, message_id):
    """Print a single progress line."""
    print(
        f"  [{format_elapsed(start_time)}] "
        f"Progress {format_progress(scanned_count, total_estimate)} | "
        f"scanned {scanned_count}/{total_estimate or '?'} | "
        f"skipped {skipped_count} | new {new_count} | media {media_count} | current id {message_id}",
        flush=True,
    )


def print_status(start_time, message):
    """Print a status line with elapsed time."""
    print(f"  [{format_elapsed(start_time)}] {message}", flush=True)


def parse_date_range(date_range_text):
    """Parse YYYY-MM-DD~YYYY-MM-DD as an inclusive Asia/Taipei date range."""
    parts = [part.strip() for part in date_range_text.split("~")]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("Date range must be like 2026-05-13~2026-05-20")

    local_tz = get_local_timezone()
    start_date = datetime.strptime(parts[0], "%Y-%m-%d").date()
    end_date = datetime.strptime(parts[1], "%Y-%m-%d").date()
    if end_date < start_date:
        raise ValueError("End date must be greater than or equal to start date")

    start_local = datetime.combine(start_date, datetime.min.time(), tzinfo=local_tz)
    end_local = datetime.combine(end_date, datetime.max.time(), tzinfo=local_tz)
    return {
        "mode": "range",
        "start_utc": start_local.astimezone(timezone.utc),
        "end_utc": end_local.astimezone(timezone.utc),
        "label": f"{parts[0]}~{parts[1]}",
    }


def prompt_export_scope():
    """Prompt user for export scope."""
    while True:
        print("\n請選擇匯出範圍：")
        print("1. 全部訊息")
        print("2. 指定區間")
        choice = input("請輸入 1 或 2：").strip()

        if choice == "1":
            return {"mode": "all"}

        if choice == "2":
            while True:
                date_range_text = input("請輸入日期區間，例如 2026-05-13~2026-05-20：").strip()
                try:
                    return parse_date_range(date_range_text)
                except ValueError as e:
                    print(f"日期格式錯誤：{e}")

        print("選項錯誤，請輸入 1 或 2。")


def get_export_scope_from_args():
    """Get export scope from CLI args or prompt the user."""
    if "--incremental" in sys.argv:
        return {"mode": "incremental"}
    if "--all" in sys.argv:
        return {"mode": "all"}
    if "--range" in sys.argv:
        range_index = sys.argv.index("--range") + 1
        if range_index >= len(sys.argv):
            print("Error: --range requires a date range like 2026-05-13~2026-05-20")
            sys.exit(1)
        try:
            return parse_date_range(sys.argv[range_index])
        except ValueError as e:
            print(f"Error: invalid --range value: {e}")
            sys.exit(1)
    return prompt_export_scope()


def message_text_preview(message_dict, max_length=160):
    """Create a short plain-text preview for manifests and summaries."""
    text = message_dict.get("text", "")
    if isinstance(text, list):
        text = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in text)
    text = str(text).replace("\r", " ").replace("\n", " ").strip()
    if len(text) > max_length:
        return text[:max_length].rstrip() + "..."
    return text


def build_manifest_entry(chat_meta, message_dict, result_path, media_path):
    """Create one manifest entry for a newly exported message."""
    return {
        "chat_key": chat_meta["state_key"],
        "chat_id": chat_meta["chat_id"],
        "chat_name": chat_meta["name"],
        "category": chat_meta["category"],
        "message_id": message_dict.get("id"),
        "date": message_dict.get("date"),
        "from": message_dict.get("from"),
        "type": message_dict.get("type"),
        "text_preview": message_text_preview(message_dict),
        "media_path": media_path,
        "result_json": str(result_path),
    }


def append_index(config, manifest_entries):
    """Append manifest entries to a stable message index with de-duplication."""
    if not manifest_entries:
        return None

    output_dir = Path(config.get("export", {}).get("output_dir", "output"))
    index_path = output_dir / "_index" / "messages_index.json"
    if index_path.exists():
        try:
            with open(index_path, "r", encoding="utf-8") as f:
                index_data = json.load(f)
        except Exception:
            index_data = {"messages": []}
    else:
        index_data = {"messages": []}

    existing_keys = {
        f"{item.get('chat_key')}:{item.get('message_id')}"
        for item in index_data.get("messages", [])
    }
    for entry in manifest_entries:
        key = f"{entry.get('chat_key')}:{entry.get('message_id')}"
        if key not in existing_keys:
            index_data.setdefault("messages", []).append(entry)
            existing_keys.add(key)

    index_data["updated_at"] = local_now().strftime("%Y-%m-%dT%H:%M:%S%z")
    index_data["total_messages"] = len(index_data.get("messages", []))
    write_json(index_path, index_data)
    return index_path


def write_run_outputs(config, run_id, export_scope, chat_summaries, manifest_entries, failed_media):
    """Write run manifest, report, failed-media log, summary seed, and index."""
    output_dir = Path(config.get("export", {}).get("output_dir", "output"))
    now_text = local_now().strftime("%Y-%m-%dT%H:%M:%S%z")
    scope_label = export_scope.get("label", export_scope.get("mode", "unknown"))

    manifest_path = output_dir / "_manifests" / f"{run_id}.json"
    report_path = Path("logs") / "export_reports" / f"{run_id}.json"
    failed_media_path = Path("logs") / "failed_media" / f"{run_id}.json"
    summary_path = output_dir / "_summaries" / f"{run_id}.md"

    manifest_data = {
        "run_id": run_id,
        "generated_at": now_text,
        "scope": scope_label,
        "new_message_count": len(manifest_entries),
        "failed_media_count": len(failed_media),
        "messages": manifest_entries,
    }
    write_json(manifest_path, manifest_data)

    report_data = {
        "run_id": run_id,
        "generated_at": now_text,
        "scope": scope_label,
        "chat_count": len(chat_summaries),
        "new_message_count": len(manifest_entries),
        "failed_media_count": len(failed_media),
        "chats": chat_summaries,
        "manifest_path": str(manifest_path),
        "summary_path": str(summary_path),
    }
    write_json(report_path, report_data)
    write_json(failed_media_path, {"run_id": run_id, "generated_at": now_text, "items": failed_media})
    index_path = append_index(config, manifest_entries)

    grouped = {}
    for entry in manifest_entries:
        grouped.setdefault(entry["chat_name"], []).append(entry)

    lines = [
        f"# Telegram 新增內容摘要種子 {run_id}",
        "",
        f"- 產生時間：{now_text}",
        f"- 匯出範圍：{scope_label}",
        f"- 新增訊息：{len(manifest_entries)}",
        f"- 媒體下載失敗：{len(failed_media)}",
        "",
    ]
    for chat_name, entries in grouped.items():
        media_count = sum(1 for item in entries if item.get("media_path"))
        lines.extend([f"## {chat_name}", "", f"- 新增訊息：{len(entries)}", f"- 新增媒體：{media_count}", ""])
        for item in entries[:20]:
            preview = item.get("text_preview") or "(無文字)"
            lines.append(f"- [{item.get('date')}] #{item.get('message_id')} {preview}")
        lines.append("")

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return {
        "manifest_path": manifest_path,
        "report_path": report_path,
        "failed_media_path": failed_media_path,
        "summary_path": summary_path,
        "index_path": index_path,
    }


def make_download_progress_callback(start_time, message_id, file_name):
    """Create a Telethon download progress callback."""
    last_percent = {"value": -1}

    def callback(downloaded, total):
        if not total:
            return
        percent = int((downloaded / total) * 100)
        if percent == last_percent["value"] or (percent % 5 != 0 and percent != 100):
            return
        last_percent["value"] = percent
        print(
            f"  [{format_elapsed(start_time)}] Downloading message {message_id} | "
            f"{file_name} | {percent}% ({downloaded}/{total} bytes)",
            flush=True,
        )

    return callback


def normalize_skip_extensions(config):
    """Return configured skip extensions in normalized form."""
    extensions = config.get("media_filter", {}).get("skip_download", {}).get("extensions", [])
    normalized = []
    for item in extensions or []:
        value = str(item).strip().lower()
        if not value:
            continue
        if not value.startswith("."):
            value = "." + value
        normalized.append(value)
    return set(normalized)


def normalize_skip_mime_types(config):
    """Return configured skip MIME types in normalized form."""
    mime_types = config.get("media_filter", {}).get("skip_download", {}).get("mime_types", [])
    return {str(item).strip().lower() for item in (mime_types or []) if str(item).strip()}


def media_file_extension(media_info):
    """Get media extension from file_name or path-like fields."""
    if not media_info:
        return ""
    for key in ("file_name", "file", "photo"):
        value = media_info.get(key)
        if isinstance(value, str):
            suffix = Path(value).suffix.lower()
            if suffix:
                return suffix
    return ""


def should_skip_media_download(media_info, config):
    """Return (should_skip, reason) for configured media download rules."""
    skip_config = config.get("media_filter", {}).get("skip_download", {})
    if not skip_config.get("enabled", False) or not media_info:
        return False, None

    extension = media_file_extension(media_info)
    skip_extensions = normalize_skip_extensions(config)
    if extension and extension in skip_extensions:
        return True, f"extension {extension} is configured to skip"

    mime_type = str(media_info.get("mime_type", "")).strip().lower()
    skip_mime_types = normalize_skip_mime_types(config)
    if mime_type and mime_type in skip_mime_types:
        return True, f"MIME type {mime_type} is configured to skip"

    max_file_size_mb = skip_config.get("max_file_size_mb")
    if max_file_size_mb:
        try:
            max_bytes = int(max_file_size_mb) * 1024 * 1024
        except (TypeError, ValueError):
            max_bytes = None
        size = media_info.get("file_size") or media_info.get("photo_file_size")
        if max_bytes and isinstance(size, int) and size > max_bytes:
            return True, f"file size {size} bytes exceeds {max_file_size_mb} MB"

    return False, None


def mark_media_download_skipped(media_info, reason):
    """Return media info with skip metadata preserved for result.json."""
    updated = deepcopy(media_info) if media_info else {}
    updated["media_download_skipped"] = True
    updated["media_download_skip_reason"] = reason
    return updated


async def download_media(client, message, chat_dir, config, start_time=None):
    """Download media from a message if present."""
    if not message.media:
        return None

    # Determine subdirectory based on media type
    subdirs = {
        "photo": "photos",
        "video": "video_files",
        "voice": "voice_messages",
        "sticker": "stickers",
    }

    # Determine media type using safe hasattr checks
    media_type = None
    file_name = None
    file_ext = ""

    has_photo = hasattr(message.media, 'photo') and message.media.photo
    has_doc = hasattr(message.media, 'document') and message.media.document

    if has_photo:
        media_type = "photo"
        # Generate photo filename: photo_{message.id}@{DD-MM-YYYY_HH-MM-SS}.jpg
        date_str = message.date.strftime("%d-%m-%Y_%H-%M-%S")
        file_name = f"photo_{message.id}@{date_str}.jpg"
    elif has_doc:
        doc = message.media.document
        # Check attributes in order: voice, video, sticker, other
        for attr in doc.attributes:
            if hasattr(attr, 'voice') and attr.voice:
                media_type = "voice"
                break
            if hasattr(attr, 'video') and attr.video:
                media_type = "video"
                # Try to get original filename from video attribute
                for a in doc.attributes:
                    if hasattr(a, 'file_name') and a.file_name:
                        file_name = a.file_name
                        break
                break
            if hasattr(attr, 'sticker') and attr.sticker:
                media_type = "sticker"
                break

        if not media_type:
            media_type = "file"

        if not file_name:
            # Generate fallback filename: file_{message.id}_{document.id}
            file_name = f"file_{message.id}_{doc.id}"
            # Try to get extension from mime type
            if doc.mime_type:
                ext_map = {
                    'image/jpeg': '.jpg',
                    'image/png': '.png',
                    'image/gif': '.gif',
                    'video/mp4': '.mp4',
                    'audio/ogg': '.ogg',
                    'application/pdf': '.pdf',
                }
                file_ext = ext_map.get(doc.mime_type, '')

        file_name = file_name + file_ext
    else:
        return None

    # Get subdirectory
    subdir_name = subdirs.get(media_type, "files")
    media_dir = chat_dir / subdir_name
    media_dir.mkdir(parents=True, exist_ok=True)

    file_path = media_dir / file_name

    # Check if already exists and skip if configured
    if file_path.exists() and not config.get("export", {}).get("overwrite_existing_media", False):
        # Return relative path even if not downloaded
        if start_time is not None:
            print_status(start_time, f"Media already exists, skipped download: {Path(subdir_name) / file_name}")
        return str(Path(subdir_name) / file_name)

    # Download the media
    try:
        progress_callback = None
        if start_time is not None:
            progress_callback = make_download_progress_callback(start_time, message.id, file_name)
        await client.download_media(message.media, file=str(file_path), progress_callback=progress_callback)
    except Exception as e:
        if start_time is not None:
            print_status(start_time, f"Warning: Failed to download media from message {message.id}: {e}")
        else:
            print(f"    Warning: Failed to download media: {e}")
        return None

    return str(Path(subdir_name) / file_name)


async def sync_chat(client, chat_config, state, config, all_messages, export_scope):
    """Sync a single chat."""
    name = chat_config["name"]
    entity = chat_config["entity"]
    category = chat_config["category"]
    
    print(f"\n{'='*60}")
    print(f"Syncing chat: {name} ({entity})")
    print(f"{'='*60}")
    
    # Resolve entity
    try:
        if isinstance(entity, int) or (isinstance(entity, str) and entity.lstrip('-').isdigit()):
            chat = await client.get_entity(int(entity))
        else:
            chat = await client.get_entity(entity)
    except Exception as e:
        print(f"Error: Could not find chat '{entity}': {e}")
        return {
            "chat_name": name,
            "category": category,
            "error": str(e),
            "new_messages": 0,
            "skipped_messages": 0,
            "media_downloaded": 0,
            "scanned_messages": 0,
            "manifest_entries": [],
            "failed_media": [],
        }
    
    chat_id = chat.id
    
    # Get output directory
    output_dir = config.get("export", {}).get("output_dir", "output")
    chat_dir = get_chat_output_dir(output_dir, category, name)
    
    # Load existing result.json if present
    result_path = chat_dir / "result.json"
    existing_messages = []
    if result_path.exists():
        try:
            with open(result_path, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
                existing_messages = existing_data.get("messages", [])
        except Exception as e:
            print(f"Warning: Could not load existing result.json: {e}")
    
    # Get existing message IDs for deduplication
    existing_ids = set(msg.get("id") for msg in existing_messages)
    
    # Determine the starting point
    state_key = f"chat_{chat_id}"
    chat_meta = {
        "state_key": state_key,
        "chat_id": chat_id,
        "name": name,
        "category": category,
    }
    current_state = state.get(state_key, {})
    last_message_id = current_state.get("last_message_id", 0)
    full_export = config.get("sync", {}).get("full_export_on_first_run", True)
    scope_mode = export_scope.get("mode", "all")
    if scope_mode == "incremental" and last_message_id == 0 and existing_messages:
        existing_known_ids = [msg.get("id") for msg in existing_messages if msg.get("id")]
        if existing_known_ids:
            last_message_id = max(existing_known_ids)
            state[state_key] = {
                "last_message_id": last_message_id,
                "last_sync_at": local_now().strftime("%Y-%m-%dT%H:%M:%S%z"),
                "bootstrapped_from_result_json": True,
            }
            print(f"Bootstrapped state from existing result.json: last_message_id={last_message_id}")

    # Fetch messages
    if scope_mode == "range":
        print(f"Fetching messages in date range: {export_scope['label']}")
        print("Date range mode does not update state.json.")
    elif scope_mode == "incremental":
        print(f"Fetching only unsynced messages (last processed ID: {last_message_id})...")
    else:
        print(f"Fetching all messages (last processed ID: {last_message_id})...")

    new_messages = []
    manifest_entries = []
    failed_media = []
    media_count = 0
    scanned_count = 0
    skipped_count = 0
    start_time = time.monotonic()
    total_estimate = None
    cooldown_every = int(config.get("sync", {}).get("cooldown_every_messages", 100))
    cooldown_seconds = float(config.get("sync", {}).get("api_cooldown_seconds", 0))

    try:
        # Determine iter_messages parameters based on state
        iter_kwargs = {}
        cutoff_date = None
        range_end_date = None

        if scope_mode == "range":
            cutoff_date = export_scope["start_utc"]
            range_end_date = export_scope["end_utc"]
            print(
                f"  Range mode: {export_scope['label']} "
                f"(UTC {cutoff_date.strftime('%Y-%m-%d %H:%M:%S')} ~ {range_end_date.strftime('%Y-%m-%d %H:%M:%S')})",
                flush=True,
            )
        elif scope_mode == "incremental" and last_message_id > 0:
            # Already synced before, use incremental sync
            iter_kwargs["min_id"] = last_message_id
        elif scope_mode == "incremental" and not full_export:
            # First run but full export disabled, apply backfill limit
            backfill_days = config.get("sync", {}).get("backfill_days", 7)
            if backfill_days > 0:
                cutoff_date = datetime.now(timezone.utc) - timedelta(days=backfill_days)
                print(f"  Backfill mode: fetching messages from last {backfill_days} days (before {cutoff_date.strftime('%Y-%m-%d')})")

        if scope_mode != "range":
            try:
                total_result = await client.get_messages(chat, limit=0, **iter_kwargs)
                total_estimate = getattr(total_result, "total", None)
                if total_estimate is not None:
                    print(f"  Estimated messages to scan: {total_estimate}", flush=True)
            except Exception as e:
                print(f"  Warning: Could not estimate total messages: {e}", flush=True)

        # Fetch messages
        async for message in client.iter_messages(chat, **iter_kwargs):
            scanned_count += 1

            # Normalize message date to UTC for range/backfill comparisons.
            # Ensure message_date is timezone-aware (UTC) for comparison
            message_date = message.date
            if message_date.tzinfo is None:
                message_date = message_date.replace(tzinfo=timezone.utc)
            else:
                message_date = message_date.astimezone(timezone.utc)

            if range_end_date and message_date > range_end_date:
                if scanned_count % 50 == 0:
                    print_status(start_time, f"Skipped {scanned_count} messages newer than selected range.")
                continue

            if cutoff_date and message_date < cutoff_date:
                # Messages are fetched newest first, so when we hit the cutoff, stop
                print_status(start_time, f"Reached date cutoff after scanning {scanned_count} messages.")
                break

            # Skip already processed (in case of existing result.json but no state)
            if message.id in existing_ids:
                skipped_count += 1
                if scanned_count % 50 == 0:
                    print_progress(
                        start_time,
                        scanned_count,
                        total_estimate,
                        skipped_count,
                        len(new_messages),
                        media_count,
                        message.id,
                    )
                if cooldown_seconds > 0 and cooldown_every > 0 and scanned_count % cooldown_every == 0:
                    print_status(start_time, f"Cooldown {cooldown_seconds}s after scanning {scanned_count} messages.")
                    await asyncio.sleep(cooldown_seconds)
                continue

            # Get sender name
            sender_name = None
            if message.sender_id and message.sender:
                sender = message.sender
                if hasattr(sender, 'first_name'):
                    sender_name = f"{sender.first_name or ''} {sender.last_name or ''}".strip()
                elif hasattr(sender, 'title'):
                    sender_name = sender.title
                else:
                    sender_name = str(message.sender_id)

            # Get media info before download
            media_info = get_media_info(message)
            has_photo = hasattr(message.media, 'photo') and message.media.photo if message.media else False

            # Download media if configured
            relative_path = None
            if config.get("export", {}).get("include_media", True) and message.media:
                should_skip, skip_reason = should_skip_media_download(media_info, config)
                if should_skip:
                    media_info = mark_media_download_skipped(media_info, skip_reason)
                    print_status(start_time, f"Skipped media download from message {message.id}: {skip_reason}")
                else:
                    print_status(start_time, f"Start media download from message {message.id}...")
                    relative_path = await download_media(client, message, chat_dir, config, start_time=start_time)
                    if relative_path:
                        media_count += 1
                        print_status(start_time, f"Downloaded media: {relative_path}")
                        # Add file path to media info
                        if has_photo:
                            media_info = media_info or {}
                            media_info["photo"] = relative_path
                        else:
                            media_info = media_info or {}
                            media_info["file"] = relative_path
                    else:
                        failed_media.append({
                            "chat_key": state_key,
                            "chat_id": chat_id,
                            "chat_name": name,
                            "category": category,
                            "message_id": message.id,
                            "date": message_date.isoformat(),
                            "reason": "download_media returned no path",
                        })

            # Convert message
            msg_dict = convert_message(message, sender_name=sender_name, media_info=media_info)
            new_messages.append(msg_dict)
            manifest_entries.append(build_manifest_entry(chat_meta, msg_dict, result_path, relative_path))

            # Progress update
            if scanned_count % 50 == 0 or len(new_messages) % 25 == 0:
                print_progress(
                    start_time,
                    scanned_count,
                    total_estimate,
                    skipped_count,
                    len(new_messages),
                    media_count,
                    message.id,
                )

            if cooldown_seconds > 0 and cooldown_every > 0 and scanned_count % cooldown_every == 0:
                print_status(start_time, f"Cooldown {cooldown_seconds}s after scanning {scanned_count} messages.")
                await asyncio.sleep(cooldown_seconds)
    
    except Exception as e:
        print(f"Error fetching messages: {e}")
        return {
            "chat_name": name,
            "category": category,
            "chat_id": chat_id,
            "error": str(e),
            "new_messages": len(new_messages),
            "skipped_messages": skipped_count,
            "media_downloaded": media_count,
            "scanned_messages": scanned_count,
            "manifest_entries": manifest_entries,
            "failed_media": failed_media,
        }
    
    print(
        f"[{format_elapsed(start_time)}] Found {len(new_messages)} new messages, "
        f"skipped {skipped_count} existing, downloaded {media_count} media files.",
        flush=True,
    )

    # Update state - consider all known messages, not just new ones.
    # Date range exports intentionally do not update state.
    known_ids = [msg["id"] for msg in existing_messages + new_messages if "id" in msg]
    max_known_id = max(known_ids) if known_ids else 0
    current_last = state.get(state_key, {}).get("last_message_id", 0)

    # Only update state if we have a higher max_id or if we have existing messages but no state
    if scope_mode == "range":
        print_status(start_time, "Date range export completed. state.json was not updated.")
    elif max_known_id > current_last:
        state[state_key] = {
            "last_message_id": max_known_id,
            "last_sync_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        }
        print(f"  Updated state: last_message_id={max_known_id}")

    # Merge with existing messages and save result.json only if there are new messages
    if new_messages:
        all_existing = existing_messages + new_messages
        # Sort by ID
        all_existing.sort(key=lambda x: x["id"])

        # Build export structure
        export_data = build_export_root(name, category, chat_id, all_existing)

        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)

        print(f"Saved {len(all_existing)} total messages to result.json")
    else:
        print("No new messages to process.")

    return {
        "chat_name": name,
        "category": category,
        "chat_id": chat_id,
        "scope": export_scope.get("label", scope_mode),
        "new_messages": len(new_messages),
        "skipped_messages": skipped_count,
        "media_downloaded": media_count,
        "scanned_messages": scanned_count,
        "result_json": str(result_path),
        "manifest_entries": manifest_entries,
        "failed_media": failed_media,
    }


async def sync_chat_with_retry(client, chat_config, state, config, all_messages, export_scope):
    """Sync one chat with retry for transient Telegram/network errors."""
    sync_config = config.get("sync", {})
    retry_count = int(sync_config.get("chat_retry_count", 3))
    retry_seconds = float(sync_config.get("chat_retry_seconds", 10))
    attempts = max(1, retry_count)
    last_error = None

    for attempt in range(1, attempts + 1):
        try:
            summary = await sync_chat(client, chat_config, state, config, all_messages, export_scope)
            if summary is not None:
                return summary
        except Exception as e:
            last_error = e
            if attempt < attempts:
                print(
                    f"Chat sync failed, retry {attempt}/{attempts - 1} after {retry_seconds}s: {e}",
                    flush=True,
                )
                if retry_seconds > 0:
                    await asyncio.sleep(retry_seconds)
            else:
                print(f"Chat sync failed after {attempts} attempt(s): {e}", flush=True)

    return {
        "chat_name": chat_config.get("name", "(unknown)"),
        "category": chat_config.get("category", "(unknown)"),
        "error": str(last_error) if last_error else "sync returned no summary",
        "new_messages": 0,
        "skipped_messages": 0,
        "media_downloaded": 0,
        "scanned_messages": 0,
        "manifest_entries": [],
        "failed_media": [],
    }


async def main():
    print("\n" + "=" * 60)
    print("Telegram Chat Export Tool")
    print("=" * 60 + "\n")
    
    # Load config and state
    config = load_config()
    state = load_state()
    export_scope = get_export_scope_from_args()
    run_id = local_now().strftime("%Y%m%d_%H%M%S")
    
    # Validate API credentials
    api_id = config["telegram"]["api_id"]
    api_hash = config["telegram"]["api_hash"]
    
    if api_id == "YOUR_API_ID" or api_hash == "YOUR_API_HASH":
        print("Error: Please edit config.yaml and add your real Telegram API credentials.")
        print("Get them from https://my.telegram.org/apps")
        sys.exit(1)
    
    # Connect to Telegram
    session_name = config["telegram"].get("session_name", "my_session")
    client = TelegramClient(session_name, api_id, api_hash)
    
    print("Connecting to Telegram...")
    await client.start()
    print("Connected successfully!\n")
    
    try:
        chats = config.get("chats", [])
        if not chats:
            print("Error: No chats configured in config.yaml")
            sys.exit(1)
        
        print(f"Found {len(chats)} chat(s) to sync")
        
        chat_cooldown_seconds = float(config.get("sync", {}).get("chat_cooldown_seconds", 0))
        chat_summaries = []
        manifest_entries = []
        failed_media = []

        for index, chat_config in enumerate(chats):
            chat_summary = await sync_chat_with_retry(client, chat_config, state, config, [], export_scope)
            if chat_summary:
                manifest_entries.extend(chat_summary.pop("manifest_entries", []))
                failed_media.extend(chat_summary.pop("failed_media", []))
                chat_summaries.append(chat_summary)
            
            # Save state after each chat
            save_state(state)

            if chat_cooldown_seconds > 0 and index < len(chats) - 1:
                print(f"Cooling down {chat_cooldown_seconds}s before next chat...", flush=True)
                await asyncio.sleep(chat_cooldown_seconds)

        output_paths = write_run_outputs(config, run_id, export_scope, chat_summaries, manifest_entries, failed_media)
        print("\nRun outputs:")
        print(f"  Manifest: {output_paths['manifest_path']}")
        print(f"  Report: {output_paths['report_path']}")
        print(f"  Summary seed: {output_paths['summary_path']}")
        print(f"  Index: {output_paths['index_path']}")
        print(f"  Failed media log: {output_paths['failed_media_path']}")
        
        print("\n" + "=" * 60)
        print("Sync completed!")
        print("=" * 60 + "\n")
        
    finally:
        await client.disconnect()


if __name__ == "__main__":
    import asyncio
    # Import Telethon here to handle import error gracefully
    try:
        from telethon import TelegramClient
    except ImportError:
        print("Error: telethon is not installed. Run: pip install -r requirements.txt")
        sys.exit(1)
    
    asyncio.run(main())
