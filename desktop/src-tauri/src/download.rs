//! Saving a build file the served page offers: the person chooses where, in the native dialog.
//!
//! A link of the operator UI that saves a run's build file is a download in the webview.
//! `WebKit` asks where to write it before a byte is written; the shell answers with the place the
//! person chose in the system's save dialog, under the name the server gave the file. `WebKit`
//! writes the bytes the server sent to a new file of the app's own beside that place, whatever
//! they are: an error answer too, since no status reaches the shell. Once it has finished, the
//! shell looks at what was written, and only the file that was asked for takes the chosen place;
//! until then a file the person chose to replace is as it was. A dialog the person cancels writes
//! nothing.
//!
//! Only a build file of the running server is saved this way: the trusted origin, judged by the
//! same gate as a navigation, and a path of one of the server's three download routes. Anything
//! else a page starts as a download is refused, so a page can save nothing else to the disk. A
//! refusal is said in a dialog, as a save that failed is; only a cancelled one is not.
//! The served page calls no command of the app for this: the shell decides it, as it decides
//! every navigation, and the app's capabilities are unchanged.

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard, PoisonError};

use tauri::Url;

use crate::navigation::{Decision, Gate};

/// The title of the save dialog.
pub const DIALOG_TITLE: &str = "Save build file";

/// The longest name a download is saved under, as the server gives it.
const MOST_NAME: usize = 128;

/// Whether `text` is a plain file name, the only form the server gives a download.
fn plain(text: &str) -> bool {
    let mut chars = text.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    text.len() <= MOST_NAME
        && (first.is_ascii_alphanumeric() || first == '_')
        && chars.all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
}

/// Whether `path` is one of the server's three download routes: one build file by its sha256,
/// or all of them as a zip (`/api/runs/<root>/<run>/build-files/<sha256>` or `.../all`), or one
/// file of the run's build guide by its sha256 (`.../build-guide/files/<sha256>`, with no form
/// for all of them).
fn build_file_path(path: &str) -> bool {
    let parts: Vec<&str> = path.split('/').collect();
    let (root, run, id, all) = match parts.as_slice() {
        ["", "api", "runs", root, run, "build-files", id] => (root, run, id, *id == "all"),
        ["", "api", "runs", root, run, "build-guide", "files", id] => (root, run, id, false),
        _ => return false,
    };
    let digits = !root.is_empty() && root.len() <= 4 && root.bytes().all(|b| b.is_ascii_digit());
    let sha256 = id.len() == 64 && id.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'));
    digits && plain(run) && (all || sha256)
}

/// Whether the webview may save what `url` serves: a build file of the running server alone.
pub fn offered(gate: &Gate, url: &Url) -> bool {
    gate.decide(url) == Decision::Served
        && url.query().is_none()
        && url.fragment().is_none()
        && build_file_path(url.path())
}

/// The name the server gave the file, from where `WebKit` would put it.
///
/// `WebKit` suggests the name the server sent; the webview layer puts it in the Downloads folder
/// and, where a file of that name is already there, writes ` (n)` before its first dot. A name
/// the server gives never holds a space, so a ` (n)` is the webview's and is taken out.
pub fn suggested_name(destination: &Path) -> Option<String> {
    let name = destination.file_name()?.to_str()?;
    let given = match name.split_once(" (") {
        Some((stem, rest)) => {
            let (counter, ext) = rest.split_once(')')?;
            if counter.is_empty() || !counter.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            format!("{stem}{ext}")
        }
        None => name.to_string(),
    };
    plain(&given).then_some(given)
}

/// Where `WebKit` writes a download the person chose `chosen` for: a new name in the same folder,
/// so that taking the chosen place afterwards is one step. `WebKit` writes only to a place where
/// no file is. A folder at the chosen place is refused; anything else there is left as it is.
fn beside(chosen: &Path) -> Result<PathBuf, String> {
    if !chosen.is_absolute() {
        return Err("the chosen place is not an absolute path".to_string());
    }
    if fs::symlink_metadata(chosen).is_ok_and(|meta| meta.is_dir()) {
        return Err("the chosen place is a folder".to_string());
    }
    let folder = chosen
        .parent()
        .ok_or_else(|| "the chosen place is in no folder".to_string())?;
    Ok(folder.join(format!(
        ".physgate-{}.part",
        crate::navigation::unguessable()
    )))
}

#[link(name = "System")]
extern "C" {
    /// The system's own SHA-256 of `len` bytes at `data`, written into the 32 bytes at `md`.
    fn CC_SHA256(data: *const libc::c_void, len: u32, md: *mut u8) -> *mut u8;
}

/// The SHA-256 of `data`, as the server writes one; `None` past the size it is taken of at once.
fn sha256(data: &[u8]) -> Option<String> {
    use std::fmt::Write as _;
    let len = u32::try_from(data.len()).ok()?;
    let mut digest = [0u8; 32];
    // SAFETY: `len` bytes are read from `data`, which holds as many, and 32 written to `digest`.
    unsafe {
        CC_SHA256(data.as_ptr().cast(), len, digest.as_mut_ptr());
    }
    Some(digest.iter().fold(String::new(), |mut text, byte| {
        let _ = write!(text, "{byte:02x}");
        text
    }))
}

/// Whether the file at `path` is what `url`, a download route, serves: the file of exactly the
/// sha256 the address names, or a zip for all of them. An error answer is neither.
fn is_what_was_asked_for(url: &Url, path: &Path) -> bool {
    let Ok(data) = fs::read(path) else {
        return false;
    };
    match url.path().rsplit('/').next() {
        Some("all") => data.starts_with(b"PK\x03\x04"),
        Some(id) => sha256(&data).is_some_and(|digest| digest == id),
        None => false,
    }
}

/// One download under way: where `WebKit` writes it, and the place it is for.
#[derive(Debug, PartialEq, Eq)]
pub struct Saving {
    url: Url,
    partial: PathBuf,
    chosen: PathBuf,
}

/// The downloads under way.
#[derive(Default)]
pub struct Downloads(Mutex<Vec<Saving>>);

impl Downloads {
    fn locked(&self) -> MutexGuard<'_, Vec<Saving>> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn begun(&self, saving: Saving) {
        self.locked().push(saving);
    }

    /// `WebKit` has finished with the download of `url`, well or not. Gives the place the file
    /// was saved to, or why nothing was saved, and what was at that place is untouched; `None`
    /// when no save of it was under way (one the person cancelled ends too).
    pub fn finished(&self, url: &Url, success: bool) -> Option<Result<PathBuf, String>> {
        let mut under_way = self.locked();
        let of_it: Vec<usize> = (0..under_way.len())
            .filter(|&i| under_way[i].url == *url)
            .collect();
        // `WebKit` names a download by its address alone. Of two of one address, the one that is
        // whole is the one that ended well, and one that is not is the one that did not.
        let whole = |i: &usize| is_what_was_asked_for(url, &under_way[*i].partial);
        let at = of_it
            .iter()
            .find(|i| whole(i) == success)
            .or(of_it.first())
            .copied()?;
        let saving = under_way.remove(at);
        drop(under_way);
        let outcome = if !success {
            Err("the file did not arrive whole".to_string())
        } else if is_what_was_asked_for(url, &saving.partial) {
            fs::rename(&saving.partial, &saving.chosen)
                .map_err(|e| format!("the file could not be put in its place: {e}"))
        } else {
            Err("what the server sent is not the file that was asked for".to_string())
        };
        if outcome.is_err() {
            let _ = fs::remove_file(&saving.partial);
        }
        Some(outcome.map(|()| saving.chosen))
    }
}

/// Why a download was not begun.
#[derive(Debug, PartialEq, Eq)]
pub enum NotBegun {
    /// The person closed the save dialog. They know, so nothing is said.
    Cancelled,
    /// The app refused it, for the reason given.
    Refused(String),
}

impl NotBegun {
    /// Why, as the log has it.
    pub fn why(&self) -> &str {
        match self {
            Self::Cancelled => "the person cancelled",
            Self::Refused(why) => why,
        }
    }

    /// What the person is told of it; `None` when they cancelled it themselves.
    pub fn told(&self) -> Option<String> {
        match self {
            Self::Cancelled => None,
            // Decided before the server is asked for the file, so its log has nothing of it.
            Self::Refused(why) => Some(format!(
                "The build file was not saved: {why}.\n\nNothing was written."
            )),
        }
    }
}

/// What the person is told when a file they chose a place for was not saved.
pub fn not_saved(why: &str) -> String {
    format!(
        "The build file was not saved: {why}.\n\nNothing at the place you chose was changed. \
         Reload the page and try again; View → Show Server Log has what the server said."
    )
}

/// Decide one download the webview asks about: refuse it, or point `destination` at a new file
/// beside the place the person chose through `choose` (the save dialog, given the folder it opens
/// in and the name it offers). `Err` says why nothing is written, and whether to say so.
pub fn requested(
    gate: &Gate,
    url: &Url,
    destination: &mut PathBuf,
    choose: impl FnOnce(&Path, &str) -> Option<PathBuf>,
) -> Result<Saving, NotBegun> {
    let refused = |why: &str| NotBegun::Refused(why.to_string());
    if !offered(gate, url) {
        return Err(refused("it is not a build file of the running server"));
    }
    let name = suggested_name(destination)
        .ok_or_else(|| refused("the server gave the file no plain name"))?;
    let folder = destination
        .parent()
        .map_or_else(|| PathBuf::from("/"), Path::to_path_buf);
    let chosen = choose(&folder, &name).ok_or(NotBegun::Cancelled)?;
    let partial = beside(&chosen).map_err(NotBegun::Refused)?;
    destination.clone_from(&partial);
    Ok(Saving {
        url: url.clone(),
        partial,
        chosen,
    })
}

/// The system's save dialog, on the main thread where `WebKit` asks: the folder it opens in and
/// the name it offers. `None` when the person cancels.
pub fn save_dialog(folder: &Path, name: &str) -> Option<PathBuf> {
    rfd::FileDialog::new()
        .set_title(DIALOG_TITLE)
        .set_directory(folder)
        .set_file_name(name)
        .save_file()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testdir::TestDir;

    const SHA: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    fn url(text: &str) -> Url {
        Url::parse(text).unwrap()
    }

    fn serving() -> Gate {
        let gate = Gate::default();
        gate.serve(Some(&url("http://127.0.0.1:52011/")));
        gate
    }

    #[test]
    fn only_a_build_file_of_the_running_server_is_offered() {
        let gate = serving();
        for allowed in [
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-files/{SHA}"),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-files/all".to_string(),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{SHA}"),
        ] {
            assert!(offered(&gate, &url(&allowed)), "{allowed}");
        }
        for refused in [
            // Another origin, the right path.
            format!("http://127.0.0.1:52012/api/runs/0/run-7/build-files/{SHA}"),
            format!("https://example.com/api/runs/0/run-7/build-files/{SHA}"),
            // The server, any other path.
            "http://127.0.0.1:52011/api/runs".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-files".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/drawings/plate/svg".to_string(),
            format!(
                "http://127.0.0.1:52011/api/runs/0/run-7/build-files/{}",
                &SHA[1..]
            ),
            format!(
                "http://127.0.0.1:52011/api/runs/0/run-7/build-files/{}",
                SHA.to_uppercase()
            ),
            format!("http://127.0.0.1:52011/api/runs/x/run-7/build-files/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/.hidden/build-files/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-files/{SHA}/x"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-files/{SHA}?x=1"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-files/{SHA}#x"),
            // A guide's file: its one address form, by its sha256 alone, on the server alone.
            format!("http://127.0.0.1:52012/api/runs/0/run-7/build-guide/files/{SHA}"),
            format!("https://example.com/api/runs/0/run-7/build-guide/files/{SHA}"),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/all".to_string(),
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/all".to_string(),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/shapes/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-files/files/{SHA}"),
            format!(
                "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{}",
                &SHA[1..]
            ),
            format!(
                "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{}",
                SHA.to_uppercase()
            ),
            format!("http://127.0.0.1:52011/api/runs/x/run-7/build-guide/files/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/.hidden/build-guide/files/{SHA}"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{SHA}/x"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{SHA}?x=1"),
            format!("http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{SHA}#x"),
            "data:application/zip,PK".to_string(),
            "blob:http://127.0.0.1:52011/4f1c".to_string(),
        ] {
            assert!(!offered(&gate, &url(&refused)), "{refused}");
        }
        // With no server running, nothing is.
        let none = Gate::default();
        assert!(!offered(
            &none,
            &url("http://127.0.0.1:52011/api/runs/0/run-7/build-files/all")
        ));
    }

    #[test]
    fn the_server_s_name_is_offered_and_the_webview_s_counter_taken_out() {
        let downloads = Path::new("/Users/someone/Downloads");
        for (suggested, wanted) in [
            ("plate.svg", Some("plate.svg")),
            ("plate (1).drawing.json", Some("plate.drawing.json")),
            ("run-7-build-files (12).zip", Some("run-7-build-files.zip")),
            ("manual (2).md", Some("manual.md")),
            ("all", Some("all")),
            ("plate (x).svg", None),
            ("plate ().svg", None),
            ("a b.svg", None),
            (".env", None),
            ("x\"y.csv", None),
        ] {
            assert_eq!(
                suggested_name(&downloads.join(suggested)).as_deref(),
                wanted,
                "{suggested}"
            );
        }
    }

    #[test]
    fn a_download_is_written_only_where_the_person_chose_and_nowhere_when_cancelled() {
        let gate = serving();
        let dir = TestDir::new("download");
        let file = url(&format!(
            "http://127.0.0.1:52011/api/runs/0/run-7/build-files/{SHA}"
        ));
        let chosen = dir.path().join("kept.svg");
        let mut destination = PathBuf::from("/Users/someone/Downloads/plate (1).svg");
        let mut offered_as = None;
        let saving = requested(&gate, &file, &mut destination, |folder, name| {
            offered_as = Some((folder.to_path_buf(), name.to_string()));
            Some(chosen.clone())
        })
        .unwrap();
        assert_eq!(saving.chosen, chosen);
        assert_eq!(saving.partial, destination);
        assert_eq!(destination.parent(), Some(dir.path()), "beside it");
        assert!(!destination.exists(), "a place where no file is");
        assert_eq!(
            offered_as,
            Some((
                PathBuf::from("/Users/someone/Downloads"),
                "plate.svg".to_string()
            ))
        );
        // Cancelled: refused, and the destination is never pointed anywhere.
        let mut untouched = PathBuf::from("/Users/someone/Downloads/plate.svg");
        let said = requested(&gate, &file, &mut untouched, |_, _| None).unwrap_err();
        assert_eq!(said, NotBegun::Cancelled);
        assert_eq!(said.told(), None, "the person knows");
        assert_eq!(
            untouched,
            PathBuf::from("/Users/someone/Downloads/plate.svg")
        );
        // Not a build file of the server: the dialog is never opened.
        let mut elsewhere = PathBuf::from("/Users/someone/Downloads/x.zip");
        let mut asked = false;
        let other = url("http://127.0.0.1:52011/api/runs");
        assert!(requested(&gate, &other, &mut elsewhere, |_, _| {
            asked = true;
            None
        })
        .is_err());
        assert!(!asked);
    }

    #[test]
    fn a_save_that_is_refused_is_said_in_plain_words_for_both_address_forms() {
        let gate = serving();
        let dir = TestDir::new("download-refused");
        for form in ["build-files", "build-guide/files"] {
            let file = url(&format!(
                "http://127.0.0.1:52011/api/runs/0/run-7/{form}/{SHA}"
            ));
            let not_whole = url(&format!("http://127.0.0.1:52011/api/runs/0/run-7/{form}/x"));
            let named = "/Users/someone/Downloads/plate.svg";
            for (address, suggested, chosen, why) in [
                (&not_whole, named, None, "not a build file"),
                (
                    &file,
                    "/Users/someone/Downloads/a b.svg",
                    None,
                    "no plain name",
                ),
                // The person chose a folder.
                (&file, named, Some(dir.path().to_path_buf()), "is a folder"),
            ] {
                let mut destination = PathBuf::from(suggested);
                let refused =
                    requested(&gate, address, &mut destination, |_, _| chosen).unwrap_err();
                assert!(refused.why().contains(why), "{refused:?}");
                assert_eq!(destination, PathBuf::from(suggested), "pointed nowhere");
                let told = refused.told().unwrap_or_default();
                assert!(
                    told.contains("was not saved") && told.contains(why),
                    "{form}, {why}: told {told:?}"
                );
                assert!(!crate::commands::names_a_command(&told), "{told}");
                assert!(!told.contains(SHA), "{told}");
                // The server was not asked, so its log and a reload have nothing to give.
                assert!(told.contains("Nothing was written"), "{told}");
                assert!(!told.contains("Reload"), "{told}");
                assert!(!told.contains("Server Log"), "{told}");
            }
        }
    }

    #[test]
    fn a_file_of_the_guide_takes_its_place_only_when_it_is_the_one_its_address_names() {
        let dir = TestDir::new("download-guide");
        let kept = dir.path().join("program.ino");
        let downloads = Downloads::default();
        let file = url(&format!(
            "http://127.0.0.1:52011/api/runs/0/run-7/build-guide/files/{HELLO}"
        ));
        let save = |sent: &[u8]| {
            let mut written = PathBuf::from("/Users/someone/Downloads/program.ino");
            let saving =
                requested(&serving(), &file, &mut written, |_, _| Some(kept.clone())).unwrap();
            downloads.begun(saving);
            fs::write(&written, sent).unwrap();
            downloads.finished(&file, true).unwrap()
        };
        for sent in [
            &b"hello"[..],
            b"",
            b"PK\x03\x04 a zip",
            b"{\"error\": \"x\"}",
        ] {
            let why = save(sent).unwrap_err();
            assert!(why.contains("not the file that was asked for"), "{why}");
            assert!(names(dir.path()).is_empty(), "nothing is left");
        }
        assert_eq!(save(b"hello\n"), Ok(kept.clone()));
        assert_eq!(fs::read(&kept).unwrap(), b"hello\n");
    }

    /// The sha256 of `hello\n`.
    const HELLO: &str = "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03";

    /// A download of `id` to `chosen`, asked for and begun, with where it is written.
    fn begin(downloads: &Downloads, id: &str, chosen: &Path) -> (Url, PathBuf) {
        let file = url(&format!(
            "http://127.0.0.1:52011/api/runs/0/run-7/build-files/{id}"
        ));
        let mut written = PathBuf::from("/Users/someone/Downloads/plate.svg");
        let saving = requested(&serving(), &file, &mut written, |_, _| {
            Some(chosen.to_path_buf())
        })
        .unwrap();
        downloads.begun(saving);
        (file, written)
    }

    fn names(folder: &Path) -> Vec<String> {
        let mut names: Vec<String> = fs::read_dir(folder)
            .unwrap()
            .map(|entry| entry.unwrap().file_name().into_string().unwrap())
            .collect();
        names.sort();
        names
    }

    #[test]
    fn a_file_the_person_chose_to_replace_is_there_until_the_new_one_is_whole() {
        let dir = TestDir::new("download-replace");
        let kept = dir.path().join("kept.svg");
        fs::write(&kept, b"earlier").unwrap();
        let downloads = Downloads::default();
        let (file, written) = begin(&downloads, HELLO, &kept);
        assert_eq!(fs::read(&kept).unwrap(), b"earlier", "before a byte came");
        fs::write(&written, b"hello\n").unwrap();
        assert_eq!(fs::read(&kept).unwrap(), b"earlier", "before it finished");
        assert_eq!(downloads.finished(&file, true), Some(Ok(kept.clone())));
        assert_eq!(fs::read(&kept).unwrap(), b"hello\n");
        assert_eq!(names(dir.path()), ["kept.svg"], "nothing else is left");
        assert_eq!(downloads.finished(&file, false), None, "none under way");
        // A link at the chosen place is replaced itself, never what it points to.
        let target = dir.path().join("target.txt");
        fs::write(&target, b"pointed at").unwrap();
        let link = dir.path().join("link.svg");
        std::os::unix::fs::symlink(&target, &link).unwrap();
        let (file, written) = begin(&downloads, HELLO, &link);
        fs::write(&written, b"hello\n").unwrap();
        assert_eq!(downloads.finished(&file, true), Some(Ok(link.clone())));
        assert_eq!(fs::read(&target).unwrap(), b"pointed at");
        assert!(fs::symlink_metadata(&link).unwrap().is_file());
        // A folder there, or a place that is no whole path, is refused.
        assert!(beside(dir.path()).unwrap_err().contains("folder"));
        assert!(beside(Path::new("relative.svg")).is_err());
    }

    #[test]
    fn an_error_answer_is_never_saved_as_the_build_file() {
        let dir = TestDir::new("download-error");
        let kept = dir.path().join("kept.svg");
        fs::write(&kept, b"earlier").unwrap();
        let downloads = Downloads::default();
        let answer = b"{\"error\": \"no build file of the run has that sha256\"}";
        // The server's error, taken for the file; a file cut short; an error for the zip.
        for (id, sent, success) in [
            (HELLO, &answer[..], true),
            (HELLO, &b"hel"[..], false),
            (HELLO, &b"hello\n"[..], false),
            ("all", &answer[..], true),
            ("all", &b""[..], true),
        ] {
            let (file, written) = begin(&downloads, id, &kept);
            fs::write(&written, sent).unwrap();
            let why = downloads.finished(&file, success).unwrap().unwrap_err();
            assert_eq!(fs::read(&kept).unwrap(), b"earlier", "{why}");
            assert_eq!(names(dir.path()), ["kept.svg"], "{why}");
            let said = not_saved(&why);
            assert!(said.contains("was not saved") && said.contains(&why));
            assert!(!crate::commands::names_a_command(&said), "{said}");
        }
        let (file, written) = begin(&downloads, "all", &kept);
        fs::write(&written, b"PK\x03\x04 and the rest").unwrap();
        assert_eq!(downloads.finished(&file, true), Some(Ok(kept)));
    }

    #[test]
    fn two_saves_of_one_file_each_end_as_themselves() {
        let dir = TestDir::new("download-two");
        let downloads = Downloads::default();
        let first = dir.path().join("first.svg");
        let second = dir.path().join("second.svg");
        let (file, first_written) = begin(&downloads, HELLO, &first);
        let (_, second_written) = begin(&downloads, HELLO, &second);
        assert_ne!(first_written, second_written);
        // The second is whole first; the first is still arriving.
        fs::write(&first_written, b"hel").unwrap();
        fs::write(&second_written, b"hello\n").unwrap();
        assert_eq!(downloads.finished(&file, true), Some(Ok(second)));
        assert!(first_written.exists() && !first.exists());
        fs::write(&first_written, b"hello\n").unwrap();
        assert_eq!(downloads.finished(&file, true), Some(Ok(first)));
    }
}
