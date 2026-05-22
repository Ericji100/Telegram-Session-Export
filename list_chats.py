"""List available Telegram chats/dialogs for the user."""

import sys
import yaml
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    from telethon import TelegramClient
except ImportError:
    print("Error: telethon is not installed. Run: pip install -r requirements.txt")
    sys.exit(1)


def load_config():
    """Load configuration from config.yaml."""
    config_path = Path("config.yaml")
    if not config_path.exists():
        print("Error: config.yaml not found. Please copy config.example.yaml to config.yaml and edit it.")
        sys.exit(1)
    
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_config(config):
    """Save configuration to config.yaml."""
    with open("config.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, allow_unicode=True, sort_keys=False)


def get_local_timezone():
    """Return Asia/Taipei timezone, with a Windows-safe UTC+8 fallback."""
    try:
        return ZoneInfo("Asia/Taipei")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=8), name="Asia/Taipei")


def format_dialog_date(value):
    """Format dialog date for display."""
    if not value:
        return "(no messages)"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(get_local_timezone()).strftime("%Y-%m-%d %H:%M")


def category_from_type(chat_type):
    """Convert dialog type to export category."""
    if chat_type in ("group", "supergroup"):
        return "groups"
    if chat_type == "channel":
        return "channels"
    if chat_type == "personal":
        return "personal"
    return "groups"


def entity_for_config(dialog):
    """Return preferred config entity for a dialog."""
    if dialog.get("username"):
        return f"@{dialog['username']}"
    return dialog["id"]


def normalize_entity(value):
    """Normalize entity for duplicate detection."""
    if isinstance(value, str):
        return value.strip().lower()
    return str(value)


async def list_dialogs(client):
    """List all dialogs the user has access to."""
    print("\n" + "=" * 80)
    print("Fetching dialogs... This may take a moment.")
    print("=" * 80 + "\n")
    
    dialogs_data = []
    
    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        
        # Determine chat type
        if hasattr(entity, 'megagroup') and entity.megagroup:
            chat_type = "supergroup"
        elif hasattr(entity, 'broadcast') and entity.broadcast:
            chat_type = "channel"
        elif hasattr(entity, 'participant'):
            chat_type = "personal"
        elif dialog.is_group:
            chat_type = "group"
        elif dialog.is_channel:
            chat_type = "channel"
        elif dialog.is_user:
            chat_type = "personal"
        else:
            chat_type = "unknown"
        
        # Get username or ID
        username = getattr(entity, 'username', None) or ""
        
        # Get title or name
        title = getattr(entity, 'title', None) or ""
        if not title:
            first_name = getattr(entity, 'first_name', None) or ""
            last_name = getattr(entity, 'last_name', None) or ""
            title = f"{first_name} {last_name}".strip() or "Unknown"
        
        # Get chat ID
        chat_id = entity.id
        
        dialogs_data.append({
            "type": chat_type,
            "id": chat_id,
            "username": username,
            "title": title,
            "last_message_at": dialog.date,
        })
    
    return dialogs_data


def sort_dialogs(dialogs):
    """Sort dialogs by last message time, newest first."""
    min_date = datetime.min.replace(tzinfo=timezone.utc)
    dialogs.sort(key=lambda x: x.get("last_message_at") or min_date, reverse=True)
    return dialogs


def print_dialogs(dialogs):
    """Print dialogs in a formatted table."""
    sort_dialogs(dialogs)
    
    print(f"\n{'No.':<5} {'Last Message':<18} {'Type':<12} {'Chat ID':<20} {'Username':<25} {'Title/Name'}")
    print("-" * 125)
    
    for index, d in enumerate(dialogs, start=1):
        username = f"@{d['username']}" if d['username'] else "(no username)"
        last_message_at = format_dialog_date(d.get("last_message_at"))
        print(f"{index:<5} {last_message_at:<18} {d['type']:<12} {d['id']:<20} {username:<25} {d['title']}")


def parse_selection(text, max_index):
    """Parse comma-separated dialog numbers."""
    text = text.strip()
    if not text:
        return []

    selected = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise ValueError(f"Invalid number: {part}")
        number = int(part)
        if number < 1 or number > max_index:
            raise ValueError(f"Number out of range: {number}")
        if number not in selected:
            selected.append(number)
    return selected


def append_selected_chats(config, dialogs, selected_numbers):
    """Append selected dialogs to config and return (added, skipped)."""
    chats = config.setdefault("chats", [])
    existing_entities = {normalize_entity(chat.get("entity")) for chat in chats}
    added = []
    skipped = []

    for number in selected_numbers:
        dialog = dialogs[number - 1]
        entity = entity_for_config(dialog)
        entity_key = normalize_entity(entity)
        if entity_key in existing_entities:
            skipped.append(dialog)
            continue

        chat_config = {
            "name": dialog["title"],
            "entity": entity,
            "category": category_from_type(dialog["type"]),
        }
        chats.append(chat_config)
        existing_entities.add(entity_key)
        added.append(chat_config)

    return added, skipped


def prompt_and_add_chats(config, dialogs):
    """Prompt user to add dialogs to config.yaml."""
    if not dialogs:
        print("No dialogs found.")
        return

    print("\n請輸入要加入 config.yaml 的序號，多個用逗號分隔。")
    print("直接按 Enter 只查看清單，不修改 config.yaml。")
    selection_text = input("序號：")

    try:
        selected_numbers = parse_selection(selection_text, len(dialogs))
    except ValueError as e:
        print(f"輸入錯誤：{e}")
        return

    if not selected_numbers:
        print("未選擇任何 chat，config.yaml 未修改。")
        return

    added, skipped = append_selected_chats(config, dialogs, selected_numbers)
    if added:
        save_config(config)

    print(f"\n已新增 {len(added)} 個 chat。")
    for item in added:
        print(f"  + {item['name']} ({item['category']}, {item['entity']})")

    print(f"已略過 {len(skipped)} 個重複 chat。")
    for item in skipped:
        print(f"  = {item['title']} ({entity_for_config(item)})")


async def main():
    config = load_config()
    
    api_id = config["telegram"]["api_id"]
    api_hash = config["telegram"]["api_hash"]
    session_name = config["telegram"].get("session_name", "my_session")
    
    # Check if API credentials are placeholders
    if api_id == "YOUR_API_ID" or api_hash == "YOUR_API_HASH":
        print("Error: Please edit config.yaml and add your real Telegram API credentials.")
        print("Get them from https://my.telegram.org/apps")
        sys.exit(1)
    
    client = TelegramClient(session_name, api_id, api_hash)
    
    print("\nConnecting to Telegram...")
    await client.start()
    print("Connected successfully!")
    
    try:
        dialogs = await list_dialogs(client)
        print_dialogs(dialogs)
        prompt_and_add_chats(config, dialogs)
        
        print("\n" + "=" * 80)
        print("Tip: You can run this again any time to add more chats to config.yaml.")
        print("=" * 80 + "\n")
        
    finally:
        await client.disconnect()


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
