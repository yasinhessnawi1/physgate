# physgate desktop app

A Mac app that shows the operator UI in its own window. It is a thin shell. It starts
`physgate ui` from a checkout on this machine, on loopback, and shows the page that server
serves. It is never a second copy of the UI.

- **A UI change needs no new app.** Rebuild the UI with `scripts/build-ui.sh` in the
  checkout the app points at. The app sees the finished build, restarts its server and
  reloads by itself. Without an operator name, the view stays where it was. With an operator
  name set, the page opens at its first view, because the operator's address holds the action
  token and no view.
- **A change to the app itself** (anything under `desktop/`) reaches the installed app
  through its own updater. It offers the new version at its next start, or from
  **physgate → Check for Shell Update…**. One click installs it and reopens the app.

## Install (once)

You need Rust (`brew install rust`), Node 22 and pnpm. In a Terminal, from the repository:

```sh
scripts/build-desktop.sh --install
```

That builds the app, takes about three minutes the first time, and puts it in
`~/Applications/physgate.app`. Open it from Spotlight or Finder. It isn't downloaded from
the internet, so macOS opens it without a warning.

## The first start: welcome, engine, then the operator UI

1. **Welcome.** A seven-second intro plays once. **Skip**, Esc or Return passes it, and
   **physgate → Replay Intro** shows it again. With reduced motion turned on in System
   Settings, it shows as a still.
2. **Engine.** You choose how physgate's roles reach a model. Two choices work today:
   - **Claude Code**, signed in with your Claude subscription.
     - **If Claude Code is missing,** the app opens Terminal with Anthropic's official
       installer when you click. Terminal prints the installer's command
       (`curl -fsSL https://claude.ai/install.sh | bash`) and runs it only once you press
       Return there. The app downloads nothing itself. Then **Check again**.
     - **Sign in** runs `claude setup-token` inside the app and opens your browser. The
       token it prints goes straight into the macOS Keychain and is never shown. If that
       doesn't work, **Sign in in Terminal instead** runs it in Terminal, and you paste the
       token into a masked field.
   - **The Claude API**, with an API key.
     - Paste the key into the masked field, then **Keep key…**: a confirmation names what is
       written before the key goes into the Keychain, and nothing is sent anywhere.
     - **Test key (contacts Anthropic)** makes one request, only when you click it, and says
       whether Anthropic accepts the key.
     - Choose an implementing and a reviewing model. They must differ.

   Other providers, and a model run on this Mac, are listed as **Not yet**. The
   local-model card shows what this Mac could run (chip, memory, GPU cores, free disk, and
   which models would fit), but nothing is downloaded. **Continue to the operator UI…**
   asks first, naming the engine (and its models) it keeps. **Set up later** skips the
   step, and **physgate → Engine…** returns to it.
3. **The operator UI.** The app serves `~/physgate-runs` without asking. It makes the
   folder on the first start (readable by you only), uses it as it is afterwards, and
   refuses it if it is a link. With no runs yet, the operator UI opens as usual and shows
   its own empty state; runs appear as soon as one is made there. A run is still made
   from Terminal, in two steps; once it has been started there, the app can resume it
   (see **Resuming a run from the app** below):

   ```sh
   physgate decompose <brief> --seed <seed> --run-id <id> --params <params.json> --target <repository> --run-dir ~/physgate-runs/<id> --install <hooks folder> --review-root ~/review-scratch
   physgate run --run-dir ~/physgate-runs/<id> --target <repository> --install <hooks folder> --review-root ~/review-scratch
   ```

**Runs still use Claude Code today.** What the engine step stores (the engine, and for the
API the two models) is a record for later. A run still uses the credential and models its
own parameters name. A run on an API key spends as soon as it is started: nothing asks
first.

### Resuming a run from the app

**Run → Resume <run>…** starts a run again that waits, for a decision you have since taken
in the app, or because the command that drove it has stopped. It runs the same command a
person would type, from the checkout the run was recorded on:

```sh
physgate resume --run-dir ~/physgate-runs/<id> --target <repository> --install <hooks folder> --review-root ~/review-scratch
```

- **Only from the menu bar.** No page can ask for it: the app has no command for it that a
  page could call, and the operator server still starts nothing. The menu lists at most the
  twenty newest runs; **Run → Look for Runs Again** reads the served folders again.
- **You are asked first.** A native dialog names the run, the commit, the account, and
  every folder the command is given. Nothing starts until you confirm, and everything is
  read once more after you do; if anything changed meanwhile, nothing starts.
- **Every argument comes from the run's own records,** never from a page:
  - the run folder is a real folder in a served folder (a link is refused), holding
    `run.json` and `events.jsonl`, each a real file;
  - the hooks folder is the one the run's last installation check recorded, and the review
    folder the one in the run's `review_root.json`;
  - the target repository isn't recorded by a run, so you pick it once per run in a folder
    dialog. It must hold the commit the run was made on, and be the repository the run's own
    worktree (`worktrees/_integration` in its folder) belongs to, so a clone or an older copy is
    refused. It is kept in the settings once the run has started with it.
  Each value is passed as an argument of its own, and only absolute paths are passed, so a
  crafted folder name cannot add a flag. A folder whose name holds a line break, an
  invisible character or a mark that turns text around is refused, so the dialog shows
  every name as it is.
- **A finished run is said to be finished.** The menu lists it like any other, and the dialog
  says so before you confirm: a resume of it takes a decision made since, or only adds lines to
  its log. The app asks the run's own harness, which reads the log and writes nothing; with no
  answer within 15 seconds, the dialog says nothing of it.
- **The checkout is chosen by the run's commit.** The app looks among the worktrees of the
  checkout it serves from for the one whose head is the commit in `run.json`
  (`harness.commit`), with nothing uncommitted and with its `.venv`. Without one it
  refuses and names the commit.
- **One driver per run.** The app refuses a run that a command is driving already, here
  or in a terminal, and it starts one run only once at a time. It starts only runs recorded
  on a harness that refuses a second driver itself (commit `c9c0858d` or later, from
  1 December 2026); an older run is refused with a note to resume it at the terminal,
  because its own code would let a terminal command drive it beside the app's. For a run
  the app does start, a terminal command that takes the run between the app's question
  and its start is refused by the harness, or the app's command is, before either stops or
  writes anything, and the app shows such a refusal as the harness worded it. So two
  commands never drive the same run at once, as long as every command that drives it is
  run from that commit or later.
- **The account named is the one used.** The dialog names the account the run recorded;
  if the token kept in the Keychain belongs to another account, the harness refuses the
  resume, and the app shows why.
- **Only runs on a Claude subscription** (`auth: subscription`). A run on an API key is
  resumed from Terminal. A run that has recorded no hooks folder or review folder yet
  (decomposed without a plan review, never started) gets its first start from Terminal.
  A run decomposed with a plan review has both, and the menu starts it with `physgate run`
  given the same four folders.
- **The credential is read from the Keychain at the start** and put in that one command's
  environment. Both credential variables are first removed from what the command
  inherits, so only the one the run's mode names reaches it, with the value from the
  Keychain. The operator server is started without either.
- **The run is its own process.** It has a process group of its own and no standard
  input, and quitting the app leaves it going. What it writes goes to an owner-only file
  in `run-logs/` in the app's folder, never into the run's folder. When it stops, the app says
  where: at a decision it waits for, at the account's usage limit (and when it can go on),
  halted, or escalated. If it refuses to go on, the app shows the harness's own reason from
  that file, with the values given beside it. The reason is never hidden: where it names a
  terminal command, only that command is left out of what is shown, and so is a credential. A
  very long value is cut; the file has it whole.
- **A build guide may follow.** When the run ends complete, the harness writes its build guide
  with a process of its own, on the same account; one real guide took 4 calls and 2.98 USD.
  **Run → Stop** does not reach that process. Until it ends, some minutes later, a resume of
  that run is refused, and so is making its drawings, pictures, firmware images or 3D models.
  To have none, start or resume the run once from
  Terminal with `--no-build-guide`; `--build-guide-tokens N` sets its most tokens. The run keeps both.
- **Run → Stop <run>** asks a run started since the app was opened to stop, the way `kill`
  in a terminal would (after a dialog naming the run). The harness then ends its sessions
  and removes their credentials. A run started in an earlier launch, or from a terminal,
  is not listed there.
- **The run finds Claude Code and the history tool the way a terminal command does.** An
  app opened from the Dock or Finder has only the system's short `PATH`, so once per
  launch the app asks your login shell (`zsh -l`) for its `PATH`, and nothing else of its
  environment, and gives that to each run it starts. Only the absolute entries are kept, in
  their order; an empty or relative one is left out, and `shell.log` says how many were, not
  which. If the login shell gives no `PATH`, the run gets the app's own, and so it does if that
  `PATH` holds a character that does not show, is too long, or has no absolute entry
  (`shell.log` says so). If the harness then finds no Claude Code, or one
  other than the run recorded, it refuses and the app shows why.

### Deciding from the app

- **The name is asked for once.** On the first start after the engine step, the app asks
  who decides here. It suggests the macOS account's full name and keeps the answer in the
  settings. It then starts `physgate ui --operator <name>`, so approvals and rejections
  made in the app are recorded under that name. physgate → Operator Name… changes it.
- **"Stay read-only" is also an answer.** It asks first, because it writes the operator
  setting. The UI then reads everything and decides nothing, and each launch says so, with
  how to set a name.
- **The action token stays in memory.** The server prints the operator's address, with
  this start's action token in its fragment (`#act=…`), and the app opens exactly that
  address. The address is held in memory only: never written to a log or a file, never put
  on a command line or in an environment. A logged address shows `#act=[withheld]`.
- **Reload keeps you able to decide.** The page itself keeps the token only in memory, so
  Reload opens the operator's address again rather than reloading in place. The page then
  opens at its first view.
- **What a page keeps by itself does not last.** The ticks in a build guide, the theme and the
  density are lost when the server starts again: at each start of the app, each UI rebuild, and
  each Reload with an operator name set. The settings page's "Kept in this browser only" holds
  only until then.

### Where credentials live

- **Only in the macOS Keychain.** The service is `physgate`, and the account is the
  variable a run reads (`CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`).
- **Never anywhere else:** not in the settings, a log, the repository, or the operator UI
  the server serves. The app's commands only store a credential, forget one, or say
  whether one is kept. None hands one back.
- **The server never gets one.** `physgate ui` is started without either variable, also
  when the app itself was started somewhere that exports one. A run resumed from the menu
  is given the one its mode names, read from the Keychain for that start.
- **To start a run from Terminal,** load the credential first with this line. The app
  itself never shows it: the engine step says only that a credential is kept. It holds no
  secret. macOS asks before it hands the token over: press **Allow** each time, and
  never **Always Allow**. That would let every program of your account read the token through
  the same tool from then on, without a question:

  ```sh
  export CLAUDE_CODE_OAUTH_TOKEN="$(security find-generic-password -s physgate -a CLAUDE_CODE_OAUTH_TOKEN -w)"
  ```

- **A run goes on only on the token it started on,** unless it halted because that token was
  refused. So remove the token only when no run waits.
  If macOS does not let the app read it, the token is not gone: choose the run again and allow
  it.
- **After a shell update, macOS may ask once to allow access to the Keychain item**, on Test
  Key or when a credential is replaced. The app is signed ad hoc, so each update is a new
  app to the Keychain. Checking whether a credential is kept reads no secret and doesn't ask.
- **Only the app's own pages can call these commands.** The capability that grants them
  names no remote address, so the served operator UI can call none of them.

## Update

- **After a UI change:** nothing to do in the app. Whoever changed the UI runs
  `scripts/build-ui.sh` in the checkout, and the open app reloads.
- **After a change to the app:** run `scripts/build-desktop.sh`. Without `--install`, it
  builds the app and publishes it to the update channel. The installed app offers it, and
  you click **Install and Restart**. If the app itself did not change, nothing is
  published and the app offers nothing.

## The menu

| Menu | What it does |
|---|---|
| physgate → Check for Shell Update… | Looks for a newer app in the local update channel |
| physgate → Engine… | The engine step again: Claude Code or the Claude API, and the credential kept for runs |
| physgate → Replay Intro | The welcome intro again |
| physgate → Open Settings File | The remembered checkout, run folders, held-out paths and kit model, as JSON |
| View → Reload (⌘R) | Reloads the page. With an operator name set, starts the server again and opens the first view |
| View → Restart Server (⇧⌘R) | Reads the settings again, restarts `physgate ui` and shows it |
| View → Show Server Log | What `physgate ui` wrote on its latest start: its request log, or why it refused |
| Run → Resume <run>… | Starts a waiting run again, after a dialog naming the run, the commit and the account |
| Run → Stop <run> | Asks a run started since the app was opened to stop |
| Run → Look for Runs Again | Reads the served folders again and lists their runs |
| Checkout | Every worktree of the repository, to try a UI branch before it merges; or another folder |
| Run Folders | The folders served (`~/physgate-runs` unless you set others), and adding or removing one |

When the server can't start, the window says why in plain words, and **View → Show Server
Log** has everything the server wrote. If the UI build is missing or out of date, the
window says so: build it with `scripts/build-ui.sh` in the checkout, and the app starts the
server by itself when the build finishes. No screen of the app shows a terminal command;
the commands live here, in this README.

## What stays on this machine, and what stays local

| Where | What |
|---|---|
| `~/Library/Application Support/physgate-desktop/settings.json` | The settings |
| `~/Library/Application Support/physgate-desktop/server.log`, `shell.log` | The server's log, and the app's own notes (starts, update checks) |
| `~/Library/Application Support/physgate-desktop/run-logs/` | What each run started from the menu wrote, one owner-only file per start |
| `~/Library/Application Support/physgate-desktop/updates/` | The update channel: `latest.json` and the signed bundle it names |
| The macOS Keychain, service `physgate` | The subscription token or API key for runs, and nothing else holds them |
| `~/.config/physgate-desktop/updater.key` | The update signing key, mode 0600, made by the first build. Never in the repository |

- **Loopback only.** The app runs the checkout's own `.venv/bin/physgate ui --bind
  127.0.0.1 --port 0`. It runs the entry point directly, not `uv run`, so starting never
  syncs packages or touches the network. The port is free and chosen by the system, so it
  never collides with a server started by hand.
- **The server's checks are unchanged.** The window loads the server's address as an
  ordinary page, so its `Host` and `Origin` are the server's own and pass its checks as
  they are. Its Content-Security-Policy is untouched.
- **The page gets nothing from the app.** No capability is granted to any remote address,
  so every call into the app from the served page is refused. Every control is in the
  native menu bar, resuming and stopping a run included. The app tells the page one thing,
  that it is shown in the app; the page can neither change that nor answer it.
- **The page saves only a run's build files.** One file by its sha256 or all of them in a zip,
  and one file of the build guide by its sha256, from the running server alone. You choose the
  place in the save dialog, and the file takes it only when its sha256 is the one in its
  address (the zip, when it is a zip). A save that is refused or fails is said in a dialog, and
  `shell.log` has a line of it.
- **The window goes only where the app sends it.** Every navigation the webview starts is
  decided first:
  - **The server's origin:** scheme, host and port, compared whole. This is the origin the
    app's own child announced, after the loopback check. A page cannot choose it.
  - **The app's own status page:** only at the exact address the app itself just sent the
    window to, with a one-use ticket. So a served page cannot show its own text in that
    page.

  Everything else is refused and logged in `shell.log`, and the window stays put: links,
  scripts and redirects alike, `data:` and `file:` addresses, another port, and `localhost`
  by name. New windows (`window.open`, `target=_blank`) are refused too. The app never opens
  your browser: where the build guide links a shop or a maker, the app shows the address as
  text you can select and copy.
- **Held-out paths and answer keys** in the settings are passed to the server as
  `--held-out` and `--answer-key`. The app never opens them. The server's own refusals
  (the checkout's `corpora`, credentials) stand whatever the settings say.
- **The kit's 3D model** (`kit_model` in the settings, by default
  `~/physgate-assets/pololu/balboa-balancing-robot-kit.glb`; a relative path is read from the
  home folder) is passed to the server as `--kit-model` only when it is a plain file under the
  home folder, reached through no link, and the checkout's server takes the option. Otherwise
  nothing is passed and the UI shows a run's own parts alone. The app never opens the file;
  the server checks it against the record beside it, and refuses to start if it fails.
- **The update channel never leaves the machine.** The updater only fetches over HTTP. So
  for the length of one check, the app serves its own `updates/` folder on `127.0.0.1` and
  a free port. It answers two requests, the manifest and the bundle the manifest names,
  then closes. A manifest naming anything but a file in that folder is refused before the
  updater runs (see below).

### Why `dangerousInsecureTransportProtocol` is set

The updater refuses a plain `http` address in a release build unless this flag is set, and
it makes no exception for loopback. The flag is set because both of the following hold:

- **The channel is loopback only, and the manifest can't change that.**
  - The updater is given two kinds of address: the manifest's, and the bundle's that the
    manifest names. The manifest is checked before the updater starts.
  - Every platform's `url` must be a plain file name in the `updates/` folder: no scheme,
    host, path, query or `..`, not a link, and the same file for all platforms. A manifest
    naming anything else (`https://…`, `http://127.0.0.1:other-port/…`, `x?y`) is refused
    whole, and no update check runs.
  - The bundle's address is then built from that file name and the app's own listener on
    `127.0.0.1`. So both addresses are that listener, and no request leaves the machine.
- **Every update is signature-checked.** The updater verifies each bundle against the
  public key built into the installed app before replacing anything, and that check can't
  be switched off. Only a bundle signed with the key in `~/.config/physgate-desktop/` is
  installed. A bundle that was changed, or signed with any other key, is refused.

The flag concerns only how the app fetches its own update. The operator server's rules
(loopback, `Host`/`Origin`, the allowlist) are not touched by it.

## For whoever works on the app

- **One app per data folder.** A second launch brings the running window forward and
  quits. The guard's socket is in your private temporary folder, not `/tmp`. A trial build
  has its own folder, so one can run beside the installed app.
- **A trial build makes nothing in `~/Library`.** It restarts itself once at start, with its
  `~/Library` (WebKit's storage and caches) inside its trial folder, in `user-home/`. The
  Keychain is not moved by this: a trial build still uses only `physgate-trial`.

- **The intro** is a Remotion composition in `intro/`. To change it, edit `intro/src/Intro.tsx`
  and render it again:

  ```sh
  cd desktop/intro && pnpm install && pnpm run render
  ```

  This writes `status/intro.gif` (an animated image, played once) and
  `status/intro-poster.png` (its last frame), which are committed. It is an image rather
  than a film because WebKit in the app won't start a film without a click, and an image
  needs no permission. Remotion is free for individuals; check its licence before a company
  uses it. The fonts in `intro/public/fonts` are IBM Plex, under the OFL.
- **A scripted walk through the onboarding**, for screenshots, is built only as a trial
  build (`scripts/build-desktop.sh --walkthrough`), never into a published app. It refuses
  to start without a stand-in Claude Code. See `src/walkthrough.rs` for
  the variables it reads: a stand-in Claude Code, a Keychain service of its own, and a
  made-up key.

- **Gates:** `scripts/check-desktop.sh` runs formatting, clippy (pedantic, warnings as
  errors) and the unit tests. It isn't part of `scripts/check.sh` or CI. Run it before
  building.
- **Only the build script's normal build is published.** It alone sets the `published`
  feature. Any other build is a trial build: `cargo build`, `cargo run`, `tauri dev`, a
  release built by hand, `--verification`, `--walkthrough`. A trial build uses the Keychain
  service `physgate-trial`, needs a trial folder of its own, and has the identifier
  `local.physgate.desktop.trial`.
- **A trial build:** `PHYSGATE_DESKTOP_HOME=<a trial folder> scripts/build-desktop.sh
  --verification` (or `--walkthrough`, which adds the scripted onboarding walk). It honours
  the switches below and is kept apart from the real install:
  - **Its own signing key,** in `~/.config/physgate-desktop/trial/`. The installed app
    refuses its bundles, wherever they end up.
  - **Its own identifier,** `local.physgate.desktop.trial`.
  - **Its own folder.** The script refuses a missing `PHYSGATE_DESKTOP_HOME`, and one that
    is (or is inside) the installed app's folder, compared after links are resolved. It
    also refuses `--install`.
  - **The built app checks the same.** It refuses to start without a trial folder of its
    own. Its run root defaults to `physgate-runs` inside that folder, and must lie inside
    that folder (judged by the folder's identity); any other run root is refused. So it never reads the installed app's
    settings, `server.pid` or update channel.
- **Trying it without touching the real install:** the `PHYSGATE_DESKTOP_…` switches exist
  only in a build with the `verification` feature (`walkthrough` includes it). A published
  build reads none of them. The switches are:
  - `PHYSGATE_DESKTOP_HOME`: settings, logs and the update channel;
  - `PHYSGATE_DESKTOP_RUNS_ROOT`: the default run folder;
  - `PHYSGATE_DESKTOP_CLAUDE`: a stand-in Claude Code;
  - `PHYSGATE_DESKTOP_TOUR`: the click-through below;
  - `PHYSGATE_DESKTOP_ACCEPT_UPDATE`: accept an update without its dialog. The bundle is
    still verified against the built-in key.

  `PHYSGATE_DESKTOP_APPLICATIONS` is the build script's own: where `--install` puts the app.
  A trial build always uses the Keychain service `physgate-trial`, fixed when it is
  compiled; it can't be pointed at `physgate`. `cargo test` touches no Keychain: one test
  does, under a service of the test process's own, and only `scripts/check-desktop.sh` runs it.
  The walkthrough refuses to start without a stand-in Claude Code.
- **A click-through inside the app's own webview:**
  ```sh
  open -n --env PHYSGATE_DESKTOP_TOUR=/tmp/tour.json path/to/a-verification-build/physgate.app
  ```
  This clicks every in-app link and the buttons on each view. It writes to the named file:
  - Content-Security-Policy violations, counted from the first byte of each page load;
  - any request to another origin;
  - the server's responses by status, every 403 listed.
- **The key is lost?** Delete `~/.config/physgate-desktop/updater.key*` and the `updates/`
  folder, then run `scripts/build-desktop.sh --install` once. The new key is built into the
  new app.
