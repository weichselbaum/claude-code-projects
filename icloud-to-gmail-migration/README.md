# iCloud to Gmail Migration

Migrate all emails from iCloud to Gmail via IMAP.

## Features

- Dry-run mode to count folders/emails before transfer
- Folder mapping (Sent Messages → [Gmail]/Sent Mail, etc.)
- Preserves read/unread status and flags
- Progress reporting
- Error handling with summary report

## Usage

### 1. Dry run (scan only)

```bash
python3 migrate.py --dry-run --icloud-password "YOUR-ICLOUD-APP-PW"
```

### 2. Full migration

```bash
python3 migrate.py \
  --icloud-password "YOUR-ICLOUD-APP-PW" \
  --gmail-email "your@gmail.com" \
  --gmail-password "YOUR-GMAIL-APP-PW"
```

## Requirements

- Python 3.x (no external dependencies)
- iCloud app-specific password: https://appleid.apple.com/account/manage
- Gmail app password: https://myaccount.google.com/apppasswords (requires 2FA)

## Folder Mapping

| iCloud | Gmail |
|--------|-------|
| INBOX | INBOX |
| Sent Messages | [Gmail]/Sent Mail |
| Drafts | [Gmail]/Drafts |
| Deleted Messages | [Gmail]/Trash |
| Junk | [Gmail]/Spam |
| Archive | [Gmail]/All Mail |
| Custom folders | iCloud/[folder name] |
