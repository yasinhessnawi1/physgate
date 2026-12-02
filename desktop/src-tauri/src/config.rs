//! Where the shell keeps its files, and the settings it remembers between launches.
//!
//! Nothing here lives in the repository: the settings name paths on this machine, and
//! the update channel is filled by the build script on this machine. The folder is
//! `~/Library/Application Support/physgate-desktop`; a build with the `verification`
//! feature reads `PHYSGATE_DESKTOP_HOME` instead, so a trial run never touches it.

use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

/// The folders the shell reads and writes, all under one root.
#[derive(Debug, Clone)]
pub struct Paths {
    root: PathBuf,
}

/// Whether this is the published build: only the build script's normal build is (see
/// build.rs). Every other build, debug or release, is a trial build.
pub const PUBLISHED_BUILD: bool = cfg!(published);

/// The installed app's own folder.
pub fn real_home() -> PathBuf {
    home().join("Library/Application Support/physgate-desktop")
}

/// `path` with every link followed and every `..` applied, one component at a time, so a
/// link is seen through whether or not what it points at exists yet.
pub fn resolved(path: &Path) -> PathBuf {
    resolve(path, 0)
}

fn resolve(path: &Path, depth: u32) -> PathBuf {
    let mut out = PathBuf::new();
    for part in path.components() {
        match part {
            std::path::Component::ParentDir => {
                out.pop();
            }
            std::path::Component::CurDir => {}
            other => {
                out.push(other);
                if depth < 40 {
                    if let Ok(target) = fs::read_link(&out) {
                        let base = out.parent().map(Path::to_path_buf).unwrap_or_default();
                        let joined = if target.is_absolute() {
                            target
                        } else {
                            base.join(target)
                        };
                        out = resolve(&joined, depth + 1);
                    }
                }
            }
        }
    }
    out
}

/// Whether `path` is `folder` or inside it. Decided by what the file system says, not by
/// spelling: any existing ancestor of the resolved `path` that is the same directory as
/// `folder` (same device and inode) counts, whatever its spelling, so a link, a `..` or
/// another capitalisation on a case-insensitive volume is caught. For a `folder` that does
/// not exist yet, the resolved paths are compared without regard to case.
pub fn within(path: &Path, folder: &Path) -> bool {
    let given = resolved(path);
    let folder = resolved(folder);
    if starts_with_ignoring_case(&given, &folder) {
        return true;
    }
    identity(&folder).is_some_and(|target| {
        given
            .ancestors()
            .any(|ancestor| identity(ancestor) == Some(target))
    })
}

/// Whether `path` lies in the existing folder `folder`, decided only by identity: some
/// ancestor of the resolved `path` must be that very directory (same device and inode).
/// No spelling of the path can stand in for that, and nothing outside `folder` passes.
pub fn inside_by_identity(path: &Path, folder: &Path) -> bool {
    identity(folder).is_some_and(|target| {
        resolved(path)
            .ancestors()
            .any(|ancestor| identity(ancestor) == Some(target))
    })
}

/// A directory's device and inode, if it exists.
fn identity(path: &Path) -> Option<(u64, u64)> {
    use std::os::unix::fs::MetadataExt;
    fs::metadata(path).ok().map(|m| (m.dev(), m.ino()))
}

fn starts_with_ignoring_case(path: &Path, prefix: &Path) -> bool {
    let words = |p: &Path| -> Vec<String> {
        p.components()
            .map(|c| c.as_os_str().to_string_lossy().to_lowercase())
            .collect()
    };
    let (path, prefix) = (words(path), words(prefix));
    path.len() >= prefix.len() && path[..prefix.len()] == prefix[..]
}

/// A trial build's folder: the one `PHYSGATE_DESKTOP_HOME` names, which must be given and
/// must not be the installed app's folder or inside it.
pub fn trial_home(given: Option<PathBuf>) -> Result<PathBuf, String> {
    let given = given.ok_or_else(|| {
        "a trial build needs PHYSGATE_DESKTOP_HOME naming a trial folder; it never uses the \
         installed app's"
            .to_string()
    })?;
    if within(&given, &real_home()) {
        return Err(format!(
            "{} is the installed app's folder, or inside it; a trial build needs a folder of its own",
            given.display()
        ));
    }
    Ok(given)
}

impl Paths {
    /// The installed app's folder in a published build. A trial build needs its own, named by
    /// `PHYSGATE_DESKTOP_HOME`, and refuses to start without it.
    pub fn from_env() -> Result<Self, String> {
        if PUBLISHED_BUILD {
            return Ok(Self::at(real_home()));
        }
        trial_home(switch("PHYSGATE_DESKTOP_HOME").map(PathBuf::from)).map(Self::at)
    }

    pub fn at(root: PathBuf) -> Self {
        Self { root }
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    /// The settings file.
    pub fn settings(&self) -> PathBuf {
        self.root.join("settings.json")
    }

    /// What the operator server wrote to its standard error on its latest start.
    pub fn server_log(&self) -> PathBuf {
        self.root.join("server.log")
    }

    /// The running server's pid and program, so a server left by a killed app is stopped
    /// at the next start.
    pub fn server_pid(&self) -> PathBuf {
        self.root.join("server.pid")
    }

    /// The shell's own notes: starts, restarts, update checks.
    pub fn shell_log(&self) -> PathBuf {
        self.root.join("shell.log")
    }

    /// What each run the app started wrote to its standard output and error: one owner-only
    /// file per start, never inside a run's own folder.
    pub fn run_logs(&self) -> PathBuf {
        self.root.join("run-logs")
    }

    /// The update channel: `latest.json` and the signed bundle it names.
    pub fn updates(&self) -> PathBuf {
        self.root.join("updates")
    }
}

/// Append a line to the shell's own log in `paths`. Never given a credential.
pub fn note(paths: &Paths, line: &str) {
    use std::io::Write as _;
    let _ = fs::create_dir_all(paths.root());
    if let Ok(mut log) = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(paths.shell_log())
    {
        let at = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |d| d.as_secs());
        let _ = writeln!(log, "{at} {line}");
    }
}

/// A switch for a trial run (`PHYSGATE_DESKTOP_…`), read only by a trial build. The
/// published build has none of them: it reads no such variable, whatever its environment
/// says.
#[cfg(not(published))]
pub fn switch(name: &str) -> Option<std::ffi::OsString> {
    std::env::var_os(name)
}

/// A switch for a trial run: never read in the published build.
#[cfg(published)]
pub fn switch(_name: &str) -> Option<std::ffi::OsString> {
    None
}

/// The user's home folder.
pub fn home() -> PathBuf {
    std::env::var_os("HOME").map_or_else(|| PathBuf::from("/"), PathBuf::from)
}

/// What the shell remembers. Every field has a default, so an old or partial file still loads.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// The physgate checkout whose `physgate ui` the shell starts.
    pub checkout: PathBuf,
    /// The folders served: each a run directory or a directory of run directories.
    pub run_folders: Vec<PathBuf>,
    /// Paths passed to the server as `--held-out`, never opened by the shell.
    pub held_out: Vec<PathBuf>,
    /// Paths passed to the server as `--answer-key`, never opened by the shell.
    pub answer_keys: Vec<PathBuf>,
    /// Whether the welcome and the engine step have been through once.
    pub onboarded: bool,
    /// Whether the intro has been shown (it is shown once; the menu replays it).
    pub intro_seen: bool,
    /// The engine chosen: `claude-code` or `claude-api` today. A record of the choice only:
    /// a run's own parameters still name its credential mode and models.
    pub engine: Option<String>,
    /// For the Claude API: the model that implements and the model that reviews. Stored
    /// for a later change to wire; never overrides a run's parameters.
    pub implementer_model: Option<String>,
    pub reviewer_model: Option<String>,
    /// Who decisions taken in the app are recorded under (`physgate ui --operator`). `None`
    /// opens the UI read-only.
    pub operator: Option<String>,
    /// Whether the app has asked for that name once; it asks only once.
    pub operator_asked: bool,
    /// The target repository of each run the app has resumed, by the run's folder: a run does
    /// not record it, so it is picked once in a folder dialog and remembered here.
    pub targets: BTreeMap<String, PathBuf>,
    /// The kit's own 3D model, passed to the server as `--kit-model` only when it is a plain
    /// file under the home folder reached through no link (`server::kit_model`). A relative
    /// path is read from the home folder. The app never opens it.
    pub kit_model: PathBuf,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            checkout: home().join("dev/physgate"),
            run_folders: Vec::new(),
            held_out: Vec::new(),
            answer_keys: Vec::new(),
            onboarded: false,
            intro_seen: false,
            engine: None,
            implementer_model: None,
            reviewer_model: None,
            operator: None,
            operator_asked: false,
            targets: BTreeMap::new(),
            kit_model: home().join(KIT_MODEL),
        }
    }
}

/// Where the kit's model is looked for, under the home folder, unless the settings say otherwise.
pub const KIT_MODEL: &str = "physgate-assets/pololu/balboa-balancing-robot-kit.glb";

impl Settings {
    /// The settings at `path`; the defaults when there is no file yet.
    ///
    /// A file that is there but unreadable is an error rather than a silent reset, so a
    /// typing mistake in a hand edit never throws away the remembered folders.
    pub fn load(path: &Path) -> Result<Self, String> {
        match fs::read_to_string(path) {
            Ok(text) => serde_json::from_str(&text)
                .map_err(|e| format!("{} is not valid settings: {e}", path.display())),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(Self::default()),
            Err(e) => Err(format!("{} could not be read: {e}", path.display())),
        }
    }

    /// Write the settings whole, through a temporary file, so a crash never leaves half a file.
    pub fn save(&self, path: &Path) -> io::Result<()> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        let text = serde_json::to_string_pretty(self).map_err(io::Error::other)?;
        let partial = path.with_extension("json.partial");
        fs::write(&partial, text + "\n")?;
        fs::rename(partial, path)
    }

    /// Add a run folder unless it is already there. Returns whether it was added.
    pub fn add_run_folder(&mut self, folder: PathBuf) -> bool {
        if self.run_folders.contains(&folder) {
            return false;
        }
        self.run_folders.push(folder);
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testdir::TestDir;

    #[test]
    fn a_trial_home_is_required_and_is_never_the_installed_apps_folder() {
        assert!(trial_home(None)
            .unwrap_err()
            .contains("PHYSGATE_DESKTOP_HOME"));
        assert!(trial_home(Some(real_home())).is_err(), "the folder itself");
        assert!(
            trial_home(Some(real_home().join("trial"))).is_err(),
            "inside it"
        );
        assert!(
            trial_home(Some(real_home().join("updates/../x"))).is_err(),
            "through .."
        );
        let dir = TestDir::new("trial-home");
        let link = dir.path().join("looks-elsewhere");
        std::os::unix::fs::symlink(real_home(), &link).unwrap();
        assert!(trial_home(Some(link.clone())).is_err(), "through a link");
        assert!(
            trial_home(Some(link.join("deeper"))).is_err(),
            "inside, through a link"
        );
        let own = dir.path().join("trial");
        assert_eq!(trial_home(Some(own.clone())), Ok(own));
    }

    #[test]
    fn inside_is_decided_by_the_file_system_not_by_spelling() {
        let dir = TestDir::new("within");
        let folder = dir.path().join("Folder");
        fs::create_dir_all(folder.join("Sub")).unwrap();
        // Another capitalisation, of the folder and of a path inside it.
        assert!(within(&dir.path().join("FOLDER"), &folder));
        assert!(within(&dir.path().join("folder/sub/new"), &folder));
        // Through a link whose own name has nothing in common.
        let link = dir.path().join("elsewhere");
        std::os::unix::fs::symlink(dir.path().join("fOlDeR"), &link).unwrap();
        assert!(within(&link.join("x"), &folder));
        // A folder that does not exist yet: its spelling, without regard to case.
        let later = dir.path().join("Later");
        assert!(within(&dir.path().join("LATER/run"), &later));
        // Neighbours are not inside.
        fs::create_dir(dir.path().join("Folder2")).unwrap();
        assert!(!within(&dir.path().join("Folder2"), &folder));
        assert!(!within(&dir.path().join("Fold"), &folder));
        assert!(!within(dir.path(), &folder), "a parent is not inside");
    }

    #[test]
    fn a_spelling_only_identity_can_recognise_is_recognised() {
        // The firmlink spelling (/System/Volumes/Data/...) of an existing folder: no link to
        // follow and no case to fold, so only the device-and-inode check can tell it is the
        // same folder.
        let dir = TestDir::new("firmlink");
        let folder = dir.path().join("Folder");
        fs::create_dir(&folder).unwrap();
        let firmlinked = PathBuf::from(format!(
            "/System/Volumes/Data{}",
            resolved(&folder).display()
        ));
        assert!(!starts_with_ignoring_case(
            &resolved(&firmlinked),
            &resolved(&folder)
        ));
        assert!(within(&firmlinked, &folder));
        assert!(within(&firmlinked.join("inside/new"), &folder));
        // And so for the installed folder, which exists on any machine that has the app.
        if real_home().exists() {
            let installed = PathBuf::from(format!(
                "/System/Volumes/Data{}",
                resolved(&real_home()).display()
            ));
            assert!(trial_home(Some(installed)).is_err());
        }
    }

    #[test]
    fn another_capitalisation_of_the_installed_folder_is_refused() {
        let home = home();
        for spelling in [
            "library/application support/PHYSGATE-DESKTOP",
            "LIBRARY/Application Support/Physgate-Desktop/trial",
        ] {
            assert!(trial_home(Some(home.join(spelling))).is_err(), "{spelling}");
        }
    }

    #[test]
    fn a_published_build_uses_the_installed_folder_and_a_trial_build_needs_its_own() {
        #[cfg(published)]
        assert_eq!(Paths::from_env().unwrap().root(), real_home());
        // A trial build's answer depends on PHYSGATE_DESKTOP_HOME, which the tests do not set;
        // whatever it is, it is never the installed folder.
        #[cfg(not(published))]
        assert!(Paths::from_env().map_or(true, |p| !within(p.root(), &real_home())));
    }

    #[test]
    fn the_build_is_published_exactly_when_the_build_script_says_so() {
        // Decided from the features themselves, not from the cfg build.rs derives: a build.rs
        // that marked every build (or every build without a trial feature) as published
        // would fail here, in whichever build the tests run.
        assert_eq!(
            PUBLISHED_BUILD,
            cfg!(feature = "published") && !cfg!(feature = "verification")
        );
    }

    #[test]
    fn switches_are_read_only_by_a_trial_build() {
        // HOME is always set, so it stands for any variable the environment holds.
        #[cfg(published)]
        assert!(
            switch("HOME").is_none(),
            "the published build read a switch"
        );
        #[cfg(not(published))]
        assert!(switch("HOME").is_some());
    }

    #[test]
    fn a_missing_file_gives_the_defaults() {
        let dir = TestDir::new("settings-missing");
        let loaded = Settings::load(&dir.path().join("settings.json")).unwrap();
        assert_eq!(loaded, Settings::default());
        assert!(
            loaded.run_folders.is_empty(),
            "there is no default run folder"
        );
        assert!(loaded.checkout.ends_with("dev/physgate"));
        assert_eq!(loaded.kit_model, home().join(KIT_MODEL));
    }

    #[test]
    fn settings_survive_a_save_and_a_load() {
        let dir = TestDir::new("settings-roundtrip");
        let path = dir.path().join("nested/settings.json");
        let mut settings = Settings::default();
        assert!(settings.add_run_folder(PathBuf::from("/runs/a")));
        assert!(
            !settings.add_run_folder(PathBuf::from("/runs/a")),
            "no duplicates"
        );
        settings.held_out.push(PathBuf::from("/held"));
        settings.save(&path).unwrap();
        assert_eq!(Settings::load(&path).unwrap(), settings);
        assert!(!path.with_extension("json.partial").exists());
    }

    #[test]
    fn a_partial_file_keeps_the_other_defaults() {
        let dir = TestDir::new("settings-partial");
        let path = dir.path().join("settings.json");
        fs::write(&path, r#"{"run_folders": ["/runs"]}"#).unwrap();
        let loaded = Settings::load(&path).unwrap();
        assert_eq!(loaded.run_folders, vec![PathBuf::from("/runs")]);
        assert_eq!(loaded.checkout, Settings::default().checkout);
    }

    #[test]
    fn a_broken_file_is_an_error_not_a_reset() {
        let dir = TestDir::new("settings-broken");
        let path = dir.path().join("settings.json");
        fs::write(&path, "{ not json").unwrap();
        let err = Settings::load(&path).unwrap_err();
        assert!(err.contains("not valid settings"), "{err}");
    }
}
