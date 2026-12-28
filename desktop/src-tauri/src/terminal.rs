//! What the app runs in a terminal: the scripts it opens in Terminal (Claude Code's installer,
//! and the sign-in fallback), and the sign-in it runs in a pseudo-terminal of its own.
//!
//! **Terminal only.** What is written here runs in a terminal: a Terminal window the person
//! opened with a click, where every line is printed before it runs, or the sign-in's own
//! pseudo-terminal, whose output the page shows filtered. None of it is ever shown on a screen
//! of the app. That is why this one file holds commands, and why the shell's no-command scan
//! leaves it out by name (and checks that it is still here, and still holds them): nothing
//! else can pass that scan by sitting in this file by accident.

/// The Claude Code subcommand that prints a long-lived token for runs.
pub const SIGN_IN: &str = "setup-token";

/// Claude Code's official installer, as its documentation gives it.
pub const INSTALL_COMMAND: &str = "curl -fsSL https://claude.ai/install.sh | bash";

/// The installer: it prints the command, waits for Return, and only then runs it, so the
/// person sees what will run and agrees to it in Terminal itself.
pub fn install_script() -> String {
    format!(
        "#!/bin/zsh\n\
         echo 'Installing Claude Code with its official installer. This is the command it runs:'\n\
         echo\n\
         echo '  {INSTALL_COMMAND}'\n\
         echo\n\
         echo 'Press Return to run it, or close this window to stop.'\n\
         read -r _\n\
         {INSTALL_COMMAND}\n\
         echo\n\
         echo 'When it says it is done, go back to the physgate app and choose Check Again.'\n"
    )
}

/// The sign-in fallback: `claude setup-token`, then the clipboard and the window cleared. From
/// the moment the token is printed the clipboard is emptied however the script ends, the window
/// closed early included.
pub fn sign_in_script(claude: &str) -> String {
    format!(
        "#!/bin/zsh\n\
         echo 'Signing Claude Code in for physgate runs.'\n\
         echo 'Your browser opens; sign in there. Then copy the token printed here,'\n\
         echo 'paste it into the physgate app, then come back here and press Return.'\n\
         echo\n\
         '{}' setup-token\n\
         empty() {{ printf '' | pbcopy; }}\n\
         trap empty EXIT\n\
         trap 'exit 129' HUP INT TERM\n\
         echo\n\
         echo 'When the app says the token is kept, press Return here.'\n\
         echo 'That empties the clipboard and clears this window, so the token is left in neither.'\n\
         read -r _\n\
         empty\n\
         clear && printf '\\033[3J'\n\
         echo 'Clipboard emptied and window cleared. You can close this window.'\n",
        claude.replace('\'', r"'\''")
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_installer_shows_its_command_and_waits_for_return_before_it_runs_it() {
        let install = install_script();
        assert!(install.starts_with("#!/bin/zsh\n"));
        let shown = install
            .find(&format!("echo '  {INSTALL_COMMAND}'"))
            .unwrap();
        let waits = install.find("read -r _\n").unwrap();
        let runs = install.find(&format!("\n{INSTALL_COMMAND}\n")).unwrap();
        assert!(shown < waits && waits < runs, "{install}");
        // It runs once, and only the command it showed.
        assert_eq!(install.matches(INSTALL_COMMAND).count(), 2);
    }

    #[test]
    fn the_sign_in_runs_only_what_it_says_and_clears_after() {
        let sign_in = sign_in_script("/Users/me/it's/claude");
        assert!(sign_in.contains(r"'/Users/me/it'\''s/claude' setup-token"));
        // The token is pasted through the clipboard and printed here: both are emptied after.
        assert!(sign_in.contains("printf '' | pbcopy"));
        assert!(sign_in.contains("clear && printf"));
        // Nothing sends the person away before the step that empties them.
        let returns = sign_in.find("read -r _").unwrap();
        assert!(
            !sign_in[..returns].contains("close this window"),
            "{sign_in}"
        );
        assert!(sign_in[..returns].contains("come back here and press Return"));
    }

    /// The sign-in script run with stand-ins for Claude Code and for the clipboard, up to where
    /// it waits for Return; `end` ends it. Returns how often the clipboard was emptied.
    fn emptied(name: &str, end: impl FnOnce(&mut std::process::Child)) -> usize {
        use std::os::unix::fs::PermissionsExt;
        use std::time::{Duration, Instant};
        let dir = crate::testdir::TestDir::new(name);
        let stand_in = |name: &str, body: &str| {
            let path = dir.path().join(name);
            std::fs::write(&path, format!("#!/bin/sh\n{body}\n")).unwrap();
            std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o700)).unwrap();
            path
        };
        let log = dir.path().join("emptied");
        let clipboard = stand_in(
            "clipboard",
            &format!("cat > /dev/null; echo x >> '{}'", log.display()),
        );
        let claude = stand_in("claude", "echo made-up-token");
        // By its whole path in place of the real one's name: the real clipboard is never reached.
        let script = sign_in_script(&claude.display().to_string())
            .replace("pbcopy", &format!("'{}'", clipboard.display()));
        assert_eq!(script.matches("clipboard'").count(), 1);
        let printed = dir.path().join("printed");
        let mut child = std::process::Command::new("/bin/zsh")
            .args(["-f", "-c", &script])
            .stdin(std::process::Stdio::piped())
            .stdout(std::fs::File::create(&printed).unwrap())
            .stderr(std::process::Stdio::null())
            .spawn()
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(20);
        while !std::fs::read_to_string(&printed)
            .unwrap()
            .contains("left in neither")
        {
            assert!(Instant::now() < deadline, "it never waited for Return");
            std::thread::sleep(Duration::from_millis(20));
        }
        end(&mut child);
        while child.try_wait().unwrap().is_none() {
            assert!(Instant::now() < deadline, "it never ended");
            std::thread::sleep(Duration::from_millis(20));
        }
        std::fs::read_to_string(&log).map_or(0, |text| text.lines().count())
    }

    #[test]
    fn the_clipboard_is_emptied_also_when_the_window_is_closed_before_return() {
        let returned = emptied("sign-in-return", |child| {
            use std::io::Write as _;
            child.stdin.take().unwrap().write_all(b"\n").unwrap();
        });
        assert!(returned >= 1, "after Return");
        // Closing a Terminal window hangs up what runs in it; Control-C interrupts it.
        for (name, signal) in [
            ("sign-in-closed", libc::SIGHUP),
            ("sign-in-interrupted", libc::SIGINT),
            ("sign-in-ended", libc::SIGTERM),
        ] {
            let emptied = emptied(name, |child| {
                let pid = i32::try_from(child.id()).unwrap();
                // SAFETY: a child this test started and has not yet reaped.
                unsafe { libc::kill(pid, signal) };
            });
            assert!(emptied >= 1, "{name}: the token stayed on the clipboard");
        }
    }
}
