# Kindle mail

`kindle-mail` sends local PDF and EPUB attachments to one configured Kindle address
through Resend. Home Manager installs the command and registers its local MCP server
with Codex on both macOS and Linux. The paper-to-kindle skill previews each delivery
before sending and uses stable request IDs to avoid duplicate retries.

## Install

From this repository on the Mac:

```sh
home-manager switch --flake .#eliassimojoki
```

Use `.#mojolake` on Linux. Start a new Codex session after activation so the server
configuration is loaded.

## Configure credentials

1. In Resend, verify the sending domain if it is not already verified. The default
   sender is `documents@kindle.elias.simojoki.dev`. Create a sending API key restricted
   to that domain for this machine.
2. In Amazon's Personal Document Settings, copy the device's Send-to-Kindle address
   and add the sender to the Approved Personal Document Email List if needed.
3. In a local terminal, run:

   ```sh
   kindle-mail setup-resend
   kindle-mail check
   ```

   Setup prompts for the Kindle address and then the API key without echoing the key.
   Use `--from-email ADDRESS` if the verified sender differs from the default.
   `check` verifies local configuration and credential availability; it does not
   validate the key with Resend or send email.

On macOS the key is stored in the login Keychain through Python keyring's native
Security.framework backend. Allow access if macOS prompts. On Linux it is stored in
Secret Service using `secret-tool`. The service name is `kindle-mail-resend` and the
account is the sender address. Keys are not put in the Nix store, config files, or
process arguments. Rerun setup to replace a key; the existing Kindle address is reused.

Non-secret configuration lives at `~/.config/kindle-mail/config.json` (mode 0600).
`KINDLE_MAIL_CONFIG` can select another config file. The default attachment limit is
18 MiB. Setup alone does not send anything.

## Deliver and record

Ask Codex to send a local PDF or EPUB. The server provides
`check_kindle_mail_setup`, `preview_kindle_delivery`, and `send_to_kindle`.
Sending has a tool approval prompt. A successful provider response confirms email
submission; check the Kindle library separately for arrival.

Machine receipts live at `~/.local/state/kindle-mail/sent.jsonl` (or under
`XDG_STATE_HOME`). Do not edit them manually. The skill adds a human-readable entry
to `~/eVault/AI Playground/Kindle Delivery Log.md` when that vault directory exists,
otherwise to `~/.local/state/kindle-mail/Kindle Delivery Log.md`.

## Verification

```sh
python3 scripts/test-kindle-mail.py -v
home-manager build --flake .#eliassimojoki
```

Unit tests mock both credential stores and all email delivery. They cover macOS
credential rotation/failure, Linux routing, config secrecy, attachment validation,
fixed recipients, and idempotent sends.
