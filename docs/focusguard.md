# FocusGuard

A small native macOS website blocker. Policy lives in `home/focusguard.nix`;
the installed root service maintains `/etc/hosts`. No Rosetta, account, cloud,
browser extension, or subscription is needed for hostname blocking or offline learning.
An optional local Chrome extension also removes already-loaded content when a break ends.
Online tutoring uses your signed-in Codex CLI account and its usage allowance.
The interface is a terminal command.

## Current policy

- YouTube, LinkedIn, and X (including the configured mobile/alternate hostnames).
- Unblocking one or more services requires a completed interactive tutoring session and a
  reason. Sessions usually take 5–10 minutes, with 1–2 problems and at most two
  evaluated attempts per problem. There is no perfect-score requirement or timer
  that forces you to wait.
- Eighteen lessons cover batching, scheduling, tensor/pipeline parallelism,
  collectives, network costs, kernel memory access, asynchronous transfers,
  latency/goodput measurement and KV cache. Exercises mix explanations, short toy
  code-reading/debugging scenarios and occasional arithmetic. Every explanation
  and application has an alternate question with its own reference and rubric.
- Completed sessions rotate to the least recently practiced eligible topic,
  preferring a different topic family. This also applies after unsuccessful
  answers and offline self-checks: gaps return later instead of forcing an
  immediate retry. KV arithmetic is allowed in at most one of any five new
  sessions; the four most recent sessions, including legacy arithmetic recall,
  determine its cooldown. `/skip` alternatives stay within the same lesson's
  classification. Unrelated prerequisite probes are no longer added.
- Previously understood explanations are skipped when a topic returns; an
  application is still required. On the first study session after upgrading from
  the KV-only curriculum, pending old work is archived as deferred, with all
  answers retained and no completion credit. New-curriculum sessions resume
  normally. Existing understanding evidence and counters are preserved.
- Online feedback evaluates your reasoning before giving a small hint. After two
  unsuccessful attempts, a reference explanation and your own reflection finish
  the problem. An application answer can demonstrate understanding even after
  clarification or a hint. Topic rotation does not depend on that assessment. Minor omissions and an
  obvious unfinished arithmetic step do not require ritual restatement; substantive
  conceptual gaps still get feedback. Independent and assisted evidence remain distinct.
  Feedback also answers questions embedded in your response and can refer to
  reasoning you gave earlier in the session. Requested explanations are answered
  directly; they do not retroactively earn independent-answer credit.
- Progress and unfinished sessions persist across runs. Assisted answers and
  offline self-checks never count as independent evidence. Curriculum progress is
  provisional exercise evidence, not a claim of perfect understanding.
- Offline mode asks you to attempt the same problems before showing references
  for self-check. Network, authentication, timeout or invalid-response errors fall
  back to this mode without losing the answer. Offline completion rotates topics
  but never awards understanding or independent-answer credit.
- The legacy typing challenge remains available. Thirty passages cover KV cache, cache offloading, GPU
  performance, scheduling, parallelism and networks, and measurement and operations.
- Legacy passages are shuffled without repeats until the set is complete. Each passage
  has two recall questions, alternating on later visits.
- Default exception: 20 minutes; maximum: 30 minutes.
- Comma-separated services share one wall-clock window and expire together; time
  runs even when neither site is in use. Other services remain blocked.
- Exceptions expire automatically and survive service restarts. Sleep counts
  toward the expiry; rolling the clock backwards closes exceptions.
- The reason is recorded locally, not assessed by AI.

## Install

Review `home/focusguard.nix`, then rebuild Home Manager and explicitly install:

```sh
cd ~/eNix-config
home-manager switch --flake path:$PWD#eliassimojoki
focusguard install
focusguard status
```

The `path:` form includes new files before they have been added to Git. Once
tracked, the usual `home-manager switch --flake .#eliassimojoki` works too.

`focusguard install` compiles the Swift source using Apple's command-line tools
(`xcrun swiftc`), signs the executable locally, and requests `sudo` to install it.
This builds natively for the current Mac; the compiler itself is not pinned by Nix.
It also prepares the Chrome extension for the current user and registers its
read-only native messaging bridge system-wide. See Chrome setup below to load it once.
Home Manager installs the command and references the policy/source, but **does not
activate or update the privileged service automatically**. After changing policy,
rebuild Home Manager and run `focusguard install` again. Reinstallation closes
existing exceptions. The passage rotation and completed-visit history are retained.
The previously installed random-character challenge remains active until both
the rebuild and `focusguard install` have completed.

Installation backs up the original hosts file, adopts mappings for the configured
domains (including the earlier manual blocks), and preserves other mappings.
It refuses a symlinked `/etc/hosts` rather than competing with another manager.
An activation failure attempts to restore the previous files and service.

## Use

```sh
focusguard unlock youtube       # defaults to 20 minutes
focusguard unlock linkedin 10
focusguard unlock x 5
focusguard unlock linkedin,x 10 # one session, both sites for the same 10-minute window
focusguard unlock youtube --offline
focusguard learn                # tutoring without any website exception
focusguard learn --offline      # question-first self-check, no model calls
focusguard progress             # next topic, evidence counts, transcript location
focusguard unlock-typing youtube # legacy passage challenge
focusguard status
focusguard lock youtube         # end one exception early
focusguard lock                 # end all exceptions
```

Multiple sites need only one learning session and one reason. The whole request
is rejected if any selected site is unknown, repeated, or already unlocked; an
existing exception cannot be extended this way. `focusguard lock` closes both,
or `focusguard lock x` closes just X without changing LinkedIn's deadline.
The same comma-separated syntax works with `unlock-typing`.
To enable this feature, update both the Home Manager wrapper and the privileged
service using the install steps above.

`learn` and `progress` do not use administrator authentication. `unlock` checks the
installed blocker and requested exception first, runs the tutor as your normal
user, then asks for your reason and grants the exception using administrator
authentication. The exception timer starts only after study and the reason are
finished. Ctrl-C or `/quit` saves the current session and grants no new exception.
Run the same command to resume (a `learn` session can also resume during `unlock`).
Use `/hint` after an attempt, `/explain` for the reference after an attempt, or
`/offline` to switch to self-check. `/skip` replaces the current question with an
unused alternative on the same topic, including at the reflection prompt. It does
not complete a question, advance the lesson, or grant access. You must still finish
the replacement. Skipped attempts are preserved in the transcript. When the
session's alternatives are exhausted, answer the current question or `/quit`;
repeated skipping cannot finish a session. Normal terminal line editing is supported.

Online assessment runs `codex exec` with a JSON output schema, an ephemeral
temporary working directory, read-only sandbox and disabled shell, browser,
apps, plugins, hooks and multi-agent features. User Codex configuration and
project instructions are excluded. Each call times out after 45 seconds and its
process group is terminated. Model text is validated and control characters are
removed before display. The model never controls site names, durations, commands
or curriculum advancement directly.

The evaluator receives the current exercise/reference/rubric, answers to that
exercise, bounded earlier learner answers in the same session, the two most
recent session summaries and bounded excerpts from
`~/learning/learner/profile.md` and the relevant mastery rows. It does not receive
the browsing reason or arbitrary notes. Full transcripts and state are saved in
`~/Library/Application Support/FocusGuardTutor/` (directory mode 0700, JSON files
0600). This creates a local record of your answers; the online excerpts are also
sent through your Codex account. `--offline` makes no model calls.

`~/learning/learner/mastery.md` remains the source of truth; this prototype does
not edit it or invent implementation/application mastery from a chat answer.
Session JSON provides evidence for a future learning-session review. Topics return
for further practice; the rotation is separate from evidence of understanding.
Anki remains the spaced-review scheduler.

For tutor-only changes, rebuild/activate Home Manager to update the command's
bundled Python source and curriculum. No privileged `focusguard install` or daemon
restart is needed. Until activation, the installed command still uses the previous
Nix store copy. The checkout command below uses the new tutor immediately and
shares the normal saved progress.

To try the tutor directly from the checkout before installing the updated wrapper:

```sh
python3 ~/eNix-config/scripts/focusguard/tutor/tutor.py learn
```

The following typing controls apply only to `unlock-typing`. The passage appears one paragraph
at a time, with a prompt to type one short line and press Enter. Paragraph,
line, and word progress are shown. Left/Right move the cursor; Backspace removes
the preceding character and forward Delete removes the character at the cursor.
Home/End (or Ctrl-A/Ctrl-E) move to the ends; Option-B/Option-F and common modified
arrow sequences move by word. Ctrl-U clears the current line. Ctrl-D deletes at
the cursor instead of canceling. A mismatch identifies the first differing word
and preserves your input.
Case, extra whitespace, straight/curly apostrophes, and ordinary punctuation are
flexible. Decimal values remain distinct. Escape, Up/Down, and unsupported escape
sequences are ignored without ending the session.

After typing, the passage is cleared from an alternate terminal screen before
the recall question appears. Write a short answer, or type `skip`. The explanation
and source links appear for self-checking; press Enter to finish. Recall is never
graded, and answers are not saved or sent anywhere. The unlock timer starts only
after the challenge and self-check are finished.

Ctrl-C cancels without unlocking. The same passage remains next, although partial
typing is not saved. Only one unlock challenge can run at a time, while the daemon
continues enforcing blocks and expiry. Bracketed paste is discarded in full,
including embedded newlines, with a notice. It does not cancel the session,
change already typed text, or reset completed lines. Only Ctrl-C deliberately
cancels; terminal disconnection and actual I/O failures can still end a session.
There is no typing-speed heuristic: buffered or fast typing is accepted. Paste
from a terminal that does not send bracketed-paste markers cannot reliably be
distinguished from typing. This is friction, not human verification.

## Passage library

`scripts/focusguard/passages.json` contains the generated passages, stable IDs,
topics, paragraphs, two recall question/answer pairs per passage, and primary-source
links. The initial set was written around the learning notes on cache offloading,
inference performance, and serving metrics. Numerical examples state their
assumptions rather than claiming live production capacities.

Generation happens ahead of time: legacy typing needs no network, API key, or model.
To refresh the collection, edit this JSON, validate it with the tests below, rebuild
Home Manager, and reinstall. The policy embeds the collection so the privileged
service does not depend on writable files in your home directory. Passages must
have 200–300 words, 3–6 paragraphs, at least two recall questions, and source links.
Changing the set of IDs starts a new shuffle; keeping IDs retains visit counts.
This rotation is only for unlock variety, not a replacement for Anki scheduling.

The tutoring curriculum is separate: `scripts/focusguard/tutor/curriculum.json`.
Its reference answers include explicit assumptions and units. Numerical fixtures
are checked in the tutor tests. `tutor.py` owns the bounded learning flow, storage,
Codex connection and offline fallback.

## What runs

`/Library/LaunchDaemons/local.focusguard.plist` starts one root service at boot.
launchd restarts it if it exits. Every two seconds it checks the hosts file, restores
owned mappings, and expires exceptions. DNS caches are flushed when hosts changes.
The service reads only its installed, root-owned policy and state, not files in
your home directory. File locking serializes exceptions with service updates.
It never blocks Terminal, Activity Monitor, or system settings.

Files under `/Library/Application Support/FocusGuard/`:

- `focusguard`: native executable.
- `policy.json`: installed policy.
- `state.json`: exceptions and their expiry (root-only).
- `learning.json`: pending rotation and completed-visit counts (root-only).
- `challenge.lock`: serializes interactive challenges without blocking the daemon.
- `requests.jsonl`: reasons and durations (root-only).
- `hosts.before-install`: initial backup (root-only).
- `service.log`: daemon errors.
- `browser-state.json`: public, root-owned block status and deadlines, refreshed
  every two seconds after successful hosts enforcement. Contains no reasons,
  tutoring history, or browsing URLs.

## Chrome setup

After running the updated `focusguard install`, open `chrome://extensions`, enable
**Developer mode**, choose **Load unpacked**, and select:

```text
~/Library/Application Support/FocusGuard/ChromeExtension
```

In Chrome's folder picker, press Cmd-Shift-G to paste this path. Pin FocusGuard if
you want quick access to the connection status and remaining break time. Load it
in each Chrome profile you use; enable **Allow in Incognito** if you use incognito.
After updating the extension files, click **Reload** on its extensions-page card.
Keep the extension directory in place. Its bundled public key gives it a stable ID.

If the service installed but Chrome setup failed, repair just the connection with:

```sh
bash ~/eNix-config/scripts/focusguard/install-browser.sh
```

This requests administrator authentication only to install the root-owned bridge
and registration; it does not rebuild or restart the service or close active breaks.
Chrome's documented system-wide registration location is
`/Library/Google/Chrome/NativeMessagingHosts/local.focusguard.browser.json`.
The bridge is `/Library/Application Support/FocusGuard/chrome-bridge` and runs as
the Chrome user. Setup does not access Chrome's profile folder, which macOS App
Data Protection can deny even when ordinary filesystem permissions allow access.

To install an implementation directly from this checkout while retaining the
currently installed policy (without activating other Home Manager changes):

```sh
bash ~/eNix-config/scripts/focusguard/install.sh \
  ~/eNix-config/scripts/focusguard \
  '/Library/Application Support/FocusGuard/policy.json'
```

This still requests administrator authentication and closes existing exceptions.
Until Home Manager is rebuilt, its `focusguard install` wrapper points to the older
source; use the checkout command above for reinstalls in the meantime.

The extension connects through Chrome native messaging to an unprivileged process
that reads only `browser-state.json`. It cannot unlock sites or read private logs.
Host permissions are limited to the configured domains; it does not request the
global `tabs` permission, send URLs to FocusGuard, or contact a server.

When a break expires, matching tabs navigate to a local “Time’s up” page. Their
original URL is retained in that tab's fragment, allowing an explicit return after
another unlock. The page's loaded state, scrolling position, and unsaved writing
are not retained. Other tabs remain untouched. Existing-page sweeps and content
scripts cover cached pages, Back/Forward, and service-worker responses; network
redirect rules also catch new navigations. Chrome scheduling means this is a
roughly one-second cutoff while awake, not a hard real-time guarantee.

Native-host disconnection blocks immediately; a missing, invalid, mismatched-policy,
or more than six-second-old daemon status also blocks. An exclamation-mark badge
indicates that FocusGuard is disconnected. This can briefly close an otherwise
valid break during service/browser startup or a stall. Sleep counts toward the
deadline, and pages are checked again on wake/activity. If site policy changes,
rerun the installer and reload the extension so its permissions match the policy.

Validation after installation: confirm the popup says connected, unlock X, open
two X tabs plus an unrelated tab, and let the break expire. Both X tabs should
show the blocked page; the unrelated tab should remain unchanged. Check Back,
reopening X, `focusguard lock x`, restarting Chrome, and sleeping past expiry.
Automated tests simulate browser events and clocks; this live Chrome check is
still required to verify installed browser behavior.

`focusguard uninstall` publishes a disabled status so the extension removes its
rules. To remove the extension itself, use **Remove** in `chrome://extensions`;
its files can then be removed from `~/Library/Application Support/FocusGuard/`.
The root-owned registration at
`/Library/Google/Chrome/NativeMessagingHosts/local.focusguard.browser.json` and bridge
at `/Library/Application Support/FocusGuard/chrome-bridge` can be removed with sudo.

## Limits

This enforces hostname mappings, not a firewall. Existing browser connections,
cached results, proxies, or applications that bypass the system resolver may
continue accessing a site. Subdomains must be listed explicitly; hosts files do
not support wildcards. It cannot allow one YouTube lecture while blocking the feed.
The optional Chrome extension addresses already-loaded browser content; other
browsers and native applications still have these limitations. Without the extension,
restart your browser when checking block/unblock behavior. There is no menu-bar UI.

Administrator access can disable the service, change policy, or uninstall it.
The internal `unlock-tutored` administrator command trusts the local wrapper's
completion decision. This is a personal focus aid, not a tamper-proof exam: an
administrator can invoke that command directly just as they can uninstall the
blocker. No model or unprivileged process can modify `/etc/hosts` itself.
Reinstalling a different policy is also an administrative bypass. The service
makes casual hosts edits ineffective; it does not remove control of your Mac.
Deleting/damaging the managed-block markers makes the service report an error
rather than risk deleting unrelated hosts content. Fix the markers or restore
the affected block if this occurs. This is another intentional recovery escape.

## Uninstall and recovery

```sh
focusguard uninstall
```

This unloads the daemon, removes its launchd plist and owned hosts mappings, and
refreshes DNS. Other hosts entries are preserved. It deliberately retains the
executable, policy, original backup, and logs for inspection/recovery. The manual
blocks adopted on installation are **not** re-added. Remove the retained directory
only after checking that you no longer need its backup. Remove the module import
from `home/darwin.nix` and rebuild to remove the command from Home Manager.

If the wrapper is unavailable:

```sh
sudo '/Library/Application Support/FocusGuard/focusguard' uninstall
```

If the executable is broken, unload it with
`sudo launchctl bootout system/local.focusguard`, remove its plist, and edit
`/etc/hosts` to remove the section between `# BEGIN FOCUSGUARD MANAGED BLOCK` and
`# END FOCUSGUARD MANAGED BLOCK`. Flush DNS with `sudo dscacheutil -flushcache`
and `sudo killall -HUP mDNSResponder`. Compare the saved backup instead of blindly
overwriting hosts: other software may have added entries since installation.

## Validation

```sh
bash scripts/focusguard/test.sh
nix build --no-link path:$PWD#homeConfigurations.eliassimojoki.activationPackage
```

Tests use temporary files and pseudo-terminals without modifying `/etc/hosts` or
loading a daemon. They cover expiry/restart/clock handling, corruption, preserving
unrelated hosts entries, repairs, cleanup, input validation, and the actual typing
challenge. They also validate the entire passage library, two rotation cycles,
history persistence, legacy policy decoding, prose normalization, editable mistakes,
normal fast keystrokes, cursor navigation and deletion, split escape sequences,
nonfatal paste with preserved text/progress, recall/skip/cancel, a complete real
passage, narrow-terminal wrapping, and terminal restoration. A production binary is compiled and checked
for native architecture.
Privileged launchd installation and browser behavior require a separate live check
after installation; automated tests do not claim to cover them.
Browser tests require Node.js. They cover permissions/registration, native-message
framing and pipe closure, public status privacy, exact domain matching, expiry,
manual lock, disconnection, stale state, simulated sleep/wake, reopen events, and
uninstall. No real Chrome profile is changed by the tests.
Tutor tests additionally cover progression, independent versus hinted answers,
advancement after clarification, replacement questions without completion credit,
exhausted alternatives, preservation of skipped attempts, retry rotation,
bounded retries, offline and malformed-response fallback, interrupted evaluation
and resumption, concurrent sessions, corruption preservation, numeric examples,
and rejecting invalid sites/durations or an old installation before starting study.
Rotation tests simulate multiple complete cycles with correct, incorrect and
offline answers, checking topic coverage and the rolling arithmetic limit. Upgrade
tests verify deferred transcripts, retained pending answers, unchanged evidence
and stable resumption under the new curriculum.
