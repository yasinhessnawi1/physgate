//! Saving a build file the served page offers: the person chooses where, in the native dialog.
//!
//! A link of the operator UI that saves a run's build file is a download in the webview.
//! `WebKit` asks where to write it before a byte is written; the shell answers with the place the
//! person chose in the system's save dialog, under the name the server gave the file, and
//! `WebKit` writes the bytes the server sent there and nowhere else. A dialog the person cancels
//! writes nothing.
//!
//! Only a build file of the running server is saved this way: the trusted origin, judged by the
//! same gate as a navigation, and a path of one of the server's two download routes. Anything
//! else a page starts as a download is refused, so a page can save nothing else to the disk.
//! The served page calls no command of the app for this: the shell decides it, as it decides
//! every navigation, and the app's capabilities are unchanged.

use std::fs;
use std::path::{Path, PathBuf};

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

/// Whether `path` is one of the server's two download routes: one build file by its sha256,
/// or all of them as a zip (`/api/runs/<root>/<run>/build-files/<sha256>` or `.../all`).
fn build_file_path(path: &str) -> bool {
    let parts: Vec<&str> = path.split('/').collect();
    let ["", "api", "runs", root, run, "build-files", id] = parts.as_slice() else {
        return false;
    };
    let digits = !root.is_empty() && root.len() <= 4 && root.bytes().all(|b| b.is_ascii_digit());
    let sha256 = id.len() == 64 && id.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'));
    digits && plain(run) && (*id == "all" || sha256)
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

/// The place the person chose, made ready for `WebKit` to write to.
///
/// `WebKit` writes a download only to a place where no file is: the save dialog has already asked
/// the person whether to replace one there, so a file (or a link, never what it points to) at
/// that exact place is removed. A folder there is refused.
fn ready(chosen: &Path) -> Result<PathBuf, String> {
    if !chosen.is_absolute() {
        return Err("the chosen place is not an absolute path".to_string());
    }
    match fs::symlink_metadata(chosen) {
        Ok(meta) if meta.is_dir() => Err("the chosen place is a folder".to_string()),
        Ok(_) => fs::remove_file(chosen)
            .map(|()| chosen.to_path_buf())
            .map_err(|e| format!("the file the person chose to replace could not be removed: {e}")),
        Err(_) => Ok(chosen.to_path_buf()),
    }
}

/// Decide one download the webview asks about: refuse it, or point `destination` at the place
/// the person chose through `choose` (the save dialog, given the folder it opens in and the
/// name it offers). `Err` says why nothing is written.
pub fn requested(
    gate: &Gate,
    url: &Url,
    destination: &mut PathBuf,
    choose: impl FnOnce(&Path, &str) -> Option<PathBuf>,
) -> Result<(), String> {
    if !offered(gate, url) {
        return Err("not a build file of the running server".to_string());
    }
    let name = suggested_name(destination)
        .ok_or_else(|| "the server gave the file no plain name".to_string())?;
    let folder = destination
        .parent()
        .map_or_else(|| PathBuf::from("/"), Path::to_path_buf);
    let chosen = choose(&folder, &name).ok_or_else(|| "the person cancelled".to_string())?;
    *destination = ready(&chosen)?;
    Ok(())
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
        requested(&gate, &file, &mut destination, |folder, name| {
            offered_as = Some((folder.to_path_buf(), name.to_string()));
            Some(chosen.clone())
        })
        .unwrap();
        assert_eq!(destination, chosen);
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
        assert!(said.contains("cancelled"), "{said}");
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
    fn a_file_the_person_chose_to_replace_is_removed_and_a_folder_is_refused() {
        let dir = TestDir::new("download-replace");
        let target = dir.path().join("target.txt");
        fs::write(&target, b"kept").unwrap();
        let link = dir.path().join("link.svg");
        std::os::unix::fs::symlink(&target, &link).unwrap();
        // The link is removed, never what it points to.
        assert_eq!(ready(&link).unwrap(), link);
        assert!(fs::symlink_metadata(&link).is_err());
        assert_eq!(fs::read(&target).unwrap(), b"kept");
        // A file there is removed, as the person confirmed in the dialog.
        assert_eq!(ready(&target).unwrap(), target);
        assert!(!target.exists());
        assert!(ready(dir.path()).unwrap_err().contains("folder"));
        assert!(ready(Path::new("relative.svg")).is_err());
    }
}
