#!/usr/bin/env python3
"""
iCloud to Gmail Email Migration Script
Migrates all emails from iCloud to Gmail via IMAP, preserving folder structure and flags.
"""

import imaplib
import email
import ssl
import sys
import time
from collections import defaultdict
from typing import Optional

# IMAP Server Configuration
ICLOUD_SERVER = "imap.mail.me.com"
ICLOUD_PORT = 993

GMAIL_SERVER = "imap.gmail.com"
GMAIL_PORT = 993

# Folder mapping from iCloud to Gmail
FOLDER_MAPPING = {
    "INBOX": "INBOX",
    "Sent Messages": "[Gmail]/Sent Mail",
    "Drafts": "[Gmail]/Drafts",
    "Deleted Messages": "[Gmail]/Trash",
    "Junk": "[Gmail]/Spam",
    "Archive": "[Gmail]/All Mail",
    "Notes": "Notes",  # Will create in Gmail
}


def connect_icloud(email_addr: str, password: str) -> imaplib.IMAP4_SSL:
    """Connect to iCloud IMAP server."""
    print(f"Connecting to iCloud ({ICLOUD_SERVER})...")
    context = ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(ICLOUD_SERVER, ICLOUD_PORT, ssl_context=context)
    imap.login(email_addr, password)
    print("✓ Connected to iCloud successfully")
    return imap


def connect_gmail(email_addr: str, password: str) -> imaplib.IMAP4_SSL:
    """Connect to Gmail IMAP server."""
    print(f"Connecting to Gmail ({GMAIL_SERVER})...")
    context = ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(GMAIL_SERVER, GMAIL_PORT, ssl_context=context)
    imap.login(email_addr, password)
    print("✓ Connected to Gmail successfully")
    return imap


def list_folders(imap: imaplib.IMAP4_SSL) -> list[tuple[str, str]]:
    """List all folders in the mailbox. Returns list of (flags, folder_name)."""
    status, folders = imap.list()
    if status != "OK":
        raise Exception("Failed to list folders")

    result = []
    for folder_data in folders:
        if folder_data is None:
            continue
        # Parse folder data: (flags) delimiter "folder_name"
        decoded = folder_data.decode() if isinstance(folder_data, bytes) else folder_data
        # Extract folder name (after the last space and quotes)
        parts = decoded.rsplit(' "', 1)
        if len(parts) == 2:
            folder_name = parts[1].rstrip('"')
        else:
            # Try another parsing approach
            parts = decoded.rsplit(' ', 1)
            folder_name = parts[-1].strip('"')

        # Extract flags
        flags_start = decoded.find('(')
        flags_end = decoded.find(')')
        flags = decoded[flags_start:flags_end+1] if flags_start >= 0 else ""

        result.append((flags, folder_name))

    return result


def count_emails_in_folder(imap: imaplib.IMAP4_SSL, folder: str) -> int:
    """Count emails in a specific folder."""
    try:
        # Try to select the folder (some folders may not be selectable)
        status, data = imap.select(f'"{folder}"', readonly=True)
        if status != "OK":
            return 0

        # Search for all messages
        status, messages = imap.search(None, "ALL")
        if status != "OK":
            return 0

        message_ids = messages[0].split() if messages[0] else []
        return len(message_ids)
    except Exception as e:
        print(f"  Warning: Could not access folder '{folder}': {e}")
        return 0


def dry_run(icloud_email: str, icloud_password: str) -> dict:
    """
    Perform a dry run: connect to iCloud and count all folders and emails.
    Returns a dictionary of folder -> email count.
    """
    print("\n" + "=" * 60)
    print("DRY RUN - Scanning iCloud mailbox")
    print("=" * 60 + "\n")

    icloud = connect_icloud(icloud_email, icloud_password)

    print("\nScanning folders...\n")
    folders = list_folders(icloud)

    folder_counts = {}
    total_emails = 0

    print(f"{'Folder':<40} {'Count':>10} {'Gmail Destination':<30}")
    print("-" * 80)

    for flags, folder_name in folders:
        # Skip non-selectable folders
        if "\\Noselect" in flags:
            continue

        count = count_emails_in_folder(icloud, folder_name)
        folder_counts[folder_name] = count
        total_emails += count

        # Determine Gmail destination
        gmail_dest = FOLDER_MAPPING.get(folder_name, f"iCloud/{folder_name}")

        print(f"{folder_name:<40} {count:>10} {gmail_dest:<30}")

    print("-" * 80)
    print(f"{'TOTAL':<40} {total_emails:>10}")
    print()

    icloud.logout()
    print("✓ Disconnected from iCloud\n")

    return folder_counts


def get_email_flags(imap: imaplib.IMAP4_SSL, msg_id: bytes) -> list[str]:
    """Get flags for a specific email."""
    status, data = imap.fetch(msg_id, "(FLAGS)")
    if status != "OK":
        return []

    # Parse flags from response
    flags_str = data[0].decode() if data[0] else ""
    flags_start = flags_str.find("FLAGS (")
    if flags_start == -1:
        return []

    flags_end = flags_str.find(")", flags_start)
    flags_content = flags_str[flags_start + 7:flags_end]

    return flags_content.split() if flags_content else []


def convert_flags_for_gmail(icloud_flags: list[str]) -> str:
    """Convert iCloud flags to Gmail-compatible flags."""
    gmail_flags = []

    for flag in icloud_flags:
        flag_lower = flag.lower()
        if "\\seen" in flag_lower:
            gmail_flags.append("\\Seen")
        if "\\flagged" in flag_lower:
            gmail_flags.append("\\Flagged")
        if "\\answered" in flag_lower:
            gmail_flags.append("\\Answered")
        if "\\draft" in flag_lower:
            gmail_flags.append("\\Draft")

    return " ".join(gmail_flags)


def ensure_gmail_folder_exists(gmail: imaplib.IMAP4_SSL, folder: str) -> bool:
    """Create a folder in Gmail if it doesn't exist."""
    if folder.startswith("[Gmail]"):
        return True  # Gmail system folders always exist

    try:
        status, _ = gmail.create(f'"{folder}"')
        if status == "OK":
            print(f"  Created folder: {folder}")
        return True
    except Exception:
        # Folder might already exist
        return True


def migrate_emails(
    icloud_email: str,
    icloud_password: str,
    gmail_email: str,
    gmail_password: str,
    folder_counts: dict
) -> dict:
    """
    Perform the actual email migration from iCloud to Gmail.
    Returns statistics about the migration.
    """
    print("\n" + "=" * 60)
    print("MIGRATION - Transferring emails from iCloud to Gmail")
    print("=" * 60 + "\n")

    icloud = connect_icloud(icloud_email, icloud_password)
    gmail = connect_gmail(gmail_email, gmail_password)

    stats = {
        "success": 0,
        "failed": 0,
        "skipped": 0,
        "errors": []
    }

    total_emails = sum(folder_counts.values())
    processed = 0

    for folder_name, count in folder_counts.items():
        if count == 0:
            continue

        # Determine Gmail destination folder
        gmail_folder = FOLDER_MAPPING.get(folder_name, f"iCloud/{folder_name}")

        print(f"\nProcessing: {folder_name} -> {gmail_folder} ({count} emails)")

        # Ensure destination folder exists
        ensure_gmail_folder_exists(gmail, gmail_folder)

        # Select source folder
        try:
            status, _ = icloud.select(f'"{folder_name}"', readonly=True)
            if status != "OK":
                print(f"  Skipping: Could not select folder")
                stats["skipped"] += count
                continue
        except Exception as e:
            print(f"  Skipping: {e}")
            stats["skipped"] += count
            continue

        # Get all message IDs
        status, messages = icloud.search(None, "ALL")
        if status != "OK" or not messages[0]:
            continue

        message_ids = messages[0].split()

        for i, msg_id in enumerate(message_ids, 1):
            processed += 1
            progress = (processed / total_emails) * 100

            try:
                # Fetch email content and flags
                status, msg_data = icloud.fetch(msg_id, "(RFC822 FLAGS)")
                if status != "OK":
                    raise Exception("Failed to fetch email")

                # Parse the response
                raw_email = None
                flags = []

                for response_part in msg_data:
                    if isinstance(response_part, tuple):
                        raw_email = response_part[1]
                        # Parse flags from the response
                        header = response_part[0].decode() if isinstance(response_part[0], bytes) else str(response_part[0])
                        if "FLAGS" in header:
                            flags_start = header.find("FLAGS (")
                            if flags_start != -1:
                                flags_end = header.find(")", flags_start)
                                flags_str = header[flags_start + 7:flags_end]
                                flags = flags_str.split() if flags_str else []

                if raw_email is None:
                    raise Exception("No email content found")

                # Convert flags for Gmail
                gmail_flags = convert_flags_for_gmail(flags)

                # Append to Gmail folder
                try:
                    # Select Gmail folder
                    gmail.select(f'"{gmail_folder}"')

                    # Append the email
                    if gmail_flags:
                        status, _ = gmail.append(
                            f'"{gmail_folder}"',
                            f"({gmail_flags})",
                            None,
                            raw_email
                        )
                    else:
                        status, _ = gmail.append(
                            f'"{gmail_folder}"',
                            None,
                            None,
                            raw_email
                        )

                    if status != "OK":
                        raise Exception("APPEND failed")

                    stats["success"] += 1

                except Exception as e:
                    raise Exception(f"Gmail append failed: {e}")

                # Progress indicator
                if i % 10 == 0 or i == len(message_ids):
                    print(f"  [{progress:5.1f}%] {folder_name}: {i}/{len(message_ids)} emails", end="\r")

            except Exception as e:
                stats["failed"] += 1
                error_msg = f"{folder_name} - Email {i}: {str(e)}"
                stats["errors"].append(error_msg)
                if len(stats["errors"]) <= 10:
                    print(f"\n  Error: {error_msg}")

        print()  # New line after folder completion

    # Cleanup
    icloud.logout()
    gmail.logout()
    print("\n✓ Disconnected from both servers")

    return stats


def print_summary(stats: dict):
    """Print migration summary."""
    print("\n" + "=" * 60)
    print("MIGRATION SUMMARY")
    print("=" * 60)
    print(f"  Successful: {stats['success']}")
    print(f"  Failed:     {stats['failed']}")
    print(f"  Skipped:    {stats['skipped']}")
    print()

    if stats["errors"]:
        print("Errors encountered:")
        for error in stats["errors"][:20]:  # Show first 20 errors
            print(f"  - {error}")
        if len(stats["errors"]) > 20:
            print(f"  ... and {len(stats['errors']) - 20} more errors")

    print("=" * 60)


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Migrate emails from iCloud to Gmail")
    parser.add_argument("--dry-run", action="store_true", help="Only scan iCloud, don't transfer")
    parser.add_argument("--icloud-email", default="lukasweichselbaum@icloud.com")
    parser.add_argument("--icloud-password", help="iCloud app-specific password")
    parser.add_argument("--gmail-email", help="Gmail address")
    parser.add_argument("--gmail-password", help="Gmail app password")

    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("iCloud to Gmail Email Migration Tool")
    print("=" * 60)

    # Get iCloud password if not provided
    icloud_password = args.icloud_password
    if not icloud_password:
        icloud_password = input("iCloud app-specific password: ").strip()

    # First, do a dry run
    print("\nStarting dry run to count emails...")
    folder_counts = dry_run(args.icloud_email, icloud_password)

    total = sum(folder_counts.values())
    print(f"\nFound {total} emails across {len(folder_counts)} folders.")

    if args.dry_run:
        print("\nDry-run mode - no transfer performed.")
        return

    proceed = input("\nDo you want to proceed with the migration? (yes/no): ").strip().lower()

    if proceed != "yes":
        print("Migration cancelled.")
        return

    # Get Gmail credentials
    gmail_email = args.gmail_email or input("Gmail email: ").strip()
    gmail_password = args.gmail_password or input("Gmail app password: ").strip()

    # Perform migration
    stats = migrate_emails(
        args.icloud_email, icloud_password,
        gmail_email, gmail_password,
        folder_counts
    )

    print_summary(stats)


if __name__ == "__main__":
    main()
