"""Interactive setup for media download skip rules."""

import sys
from pathlib import Path

import yaml


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_config(path=Path("config.yaml")):
    """Load config.yaml."""
    if not path.exists():
        print("Error: config.yaml not found. Please copy config.example.yaml to config.yaml first.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_config(config, path=Path("config.yaml")):
    """Save config.yaml."""
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, allow_unicode=True, sort_keys=False)


def normalize_extensions(text):
    """Normalize comma-separated extensions."""
    items = []
    for raw in text.split(","):
        value = raw.strip().lower()
        if not value:
            continue
        if not value.startswith("."):
            value = "." + value
        if value not in items:
            items.append(value)
    return items


def normalize_mime_types(text):
    """Normalize comma-separated MIME types."""
    items = []
    for raw in text.split(","):
        value = raw.strip().lower()
        if not value:
            continue
        if "/" not in value:
            raise ValueError(f"MIME type 格式錯誤：{value}")
        if value not in items:
            items.append(value)
    return items


def ask_choice(prompt, choices):
    """Ask for a numbered choice."""
    while True:
        print(prompt)
        for key, label in choices.items():
            print(f"{key}. {label}")
        answer = input("請輸入：").strip()
        if answer in choices:
            return answer
        print("輸入錯誤，請重新輸入。\n")


def ask_max_file_size():
    """Ask max file size in MB."""
    while True:
        answer = input("請輸入檔案大小上限 MB，例如 300；直接 Enter 表示不限制：").strip()
        if not answer:
            return None
        try:
            value = int(answer)
        except ValueError:
            print("請輸入整數，例如 300。")
            continue
        if value <= 0:
            print("請輸入大於 0 的數字。")
            continue
        return value


def build_media_filter_interactively():
    """Build media_filter config through prompts."""
    print("\n媒體下載排除設定")
    print("=" * 60)
    print("這個功能會讓符合條件的媒體只記錄訊息，不下載檔案。")
    print("常見用途：略過 .apk、.zip、.rar，或略過超過指定 MB 的大檔。\n")

    enabled_choice = ask_choice(
        "是否啟用「指定類型或大檔不下載」？",
        {"1": "啟用", "2": "不啟用"},
    )
    enabled = enabled_choice == "1"

    extensions = []
    mime_types = []
    max_file_size_mb = None

    if enabled:
        print("\n請輸入不想下載的副檔名，多個用逗號分隔。")
        print("範例：.apk,.zip,.rar,.7z,.exe,.msi")
        print("直接 Enter 表示不依副檔名排除。")
        extensions = normalize_extensions(input("副檔名："))

        print("\n是否設定檔案大小上限？")
        max_file_size_mb = ask_max_file_size()

        mime_choice = ask_choice(
            "\n是否設定 MIME type？一般使用者建議選 2，不設定。",
            {"1": "要設定 MIME type", "2": "不要設定 MIME type"},
        )
        if mime_choice == "1":
            while True:
                print("\n請輸入 MIME type，多個用逗號分隔。")
                print("範例：application/zip,application/vnd.android.package-archive")
                try:
                    mime_types = normalize_mime_types(input("MIME type："))
                    break
                except ValueError as e:
                    print(e)

    return {
        "skip_download": {
            "enabled": enabled,
            "extensions": extensions,
            "mime_types": mime_types,
            "max_file_size_mb": max_file_size_mb,
        }
    }


def print_summary(media_filter):
    """Print setup summary."""
    skip = media_filter["skip_download"]
    print("\n即將寫入以下設定：")
    print(f"- 啟用：{'是' if skip['enabled'] else '否'}")
    print(f"- 略過副檔名：{', '.join(skip['extensions']) if skip['extensions'] else '未設定'}")
    print(f"- MIME types：{', '.join(skip['mime_types']) if skip['mime_types'] else '未設定'}")
    print(f"- 大小上限：{skip['max_file_size_mb']} MB" if skip["max_file_size_mb"] else "- 大小上限：未設定")


def main():
    """Run interactive setup."""
    config = load_config()
    media_filter = build_media_filter_interactively()
    print_summary(media_filter)

    confirm = ask_choice("\n是否確認寫入 config.yaml？", {"1": "確認", "2": "取消"})
    if confirm != "1":
        print("已取消，config.yaml 未修改。")
        return

    config["media_filter"] = media_filter
    save_config(config)
    print("\n已更新 config.yaml。")
    print("之後匯出時，符合規則的媒體會只記錄訊息，不下載檔案。")


if __name__ == "__main__":
    main()
