"""Export messages to Telegram Desktop JSON format."""

from datetime import datetime
import os


def build_export_root(chat_name, chat_type, chat_id, messages):
    """
    Build the export root structure.

    Args:
        chat_name: Name of the chat
        chat_type: Type of chat (personal, groups, channels)
        chat_id: Telegram chat ID
        messages: List of converted messages

    Returns:
        dict: Export root structure
    """
    # Map our internal category to Telegram Desktop format
    # groups can be private_supergroup, channels can be public_channel or private_channel
    type_mapping = {
        "personal": "personal_chat",
        "groups": "private_supergroup",
        "group": "private_supergroup",
        "channels": "private_channel",
        "channel": "private_channel",
    }

    td_type = type_mapping.get(chat_type, "personal_chat")

    return {
        "name": chat_name,
        "type": td_type,
        "id": chat_id,
        "messages": messages,
    }


def convert_message(message, sender_name=None, media_info=None):
    """
    Convert a Telethon message to Telegram Desktop JSON format.

    Args:
        message: Telethon Message object
        sender_name: Name of the sender
        media_info: Optional dict with media information

    Returns:
        dict: Message in Telegram Desktop format
    """
    # Get text content
    text = message.text or ""

    # Build text_entities in Telegram Desktop format: {"type": "plain", "text": "..."}
    text_entities = []
    if text:
        text_entities = [{
            "type": "plain",
            "text": text
        }]

    # Build base message structure
    msg = {
        "id": message.id,
        "type": "message",
        "date": message.date.strftime("%Y-%m-%dT%H:%M:%S"),
        "date_unixtime": str(int(message.date.timestamp())),
        "from": sender_name or "",
        "from_id": f"user{message.sender_id}" if message.sender_id else None,
        "text": text,
        "text_entities": text_entities if text_entities else None,
    }

    # Remove None values
    msg = {k: v for k, v in msg.items() if v is not None and v != ""}

    # Add reply information - use reply_to_msg_id (integer), not the object
    reply_to_id = getattr(message, 'reply_to_msg_id', None)
    if reply_to_id:
        msg["reply_to_message_id"] = reply_to_id

    # Add edited information
    if message.edit_date:
        msg["edited"] = message.edit_date.strftime("%Y-%m-%dT%H:%M:%S")
        msg["edited_unixtime"] = str(int(message.edit_date.timestamp()))

    # Add media information
    if media_info:
        msg.update(media_info)

    return msg


def get_media_info(message):
    """
    Extract media information from a Telethon message.

    Args:
        message: Telethon Message object

    Returns:
        dict or None: Media information in Telegram Desktop format
    """
    if not message.media:
        return None

    media_info = {}

    # Photo - use safe check
    has_photo = hasattr(message.media, "photo") and message.media.photo
    if has_photo:
        media_info["photo"] = message.media.photo.id
        # Get file size if available
        if hasattr(message.media.photo, 'sizes'):
            for size in reversed(message.media.photo.sizes):
                if hasattr(size, 'size'):
                    media_info["photo_file_size"] = size.size
                    break

    # Document/File - use safe check
    has_doc = hasattr(message.media, "document") and message.media.document
    if has_doc:
        doc = message.media.document
        media_info["file"] = doc.id

        # File name
        file_name = None
        for attr in doc.attributes:
            if hasattr(attr, 'file_name') and attr.file_name:
                file_name = attr.file_name
                break

        if file_name:
            media_info["file_name"] = file_name

        media_info["file_size"] = doc.size
        media_info["mime_type"] = doc.mime_type

        # Determine media type from attributes first
        media_type = None

        # Check for voice
        for attr in doc.attributes:
            if hasattr(attr, 'voice') and attr.voice:
                media_type = "voice_message"
                break

        # Check for video
        if not media_type:
            for attr in doc.attributes:
                if hasattr(attr, 'video') and attr.video:
                    media_type = "video"
                    break

        # Check for sticker
        if not media_type:
            for attr in doc.attributes:
                if hasattr(attr, 'sticker') and attr.sticker:
                    media_type = "sticker"
                    break

        # Fallback to mime type
        if not media_type:
            if doc.mime_type and doc.mime_type.startswith('video/'):
                media_type = "video"
            elif doc.mime_type and doc.mime_type.startswith('audio/'):
                media_type = "audio"
            else:
                media_type = "document"

        media_info["media_type"] = media_type

    return media_info if media_info else None
