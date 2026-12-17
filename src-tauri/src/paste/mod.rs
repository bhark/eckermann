//! Puts text into the focused app: clipboard first, then a synthetic paste shortcut.
//! Line breaks are typed as Enter keys.

#[cfg(target_os = "macos")]
mod macos;
#[cfg(target_os = "linux")]
mod wayland;
#[cfg(windows)]
mod win;
#[cfg(target_os = "macos")]
use macos::Keys;
#[cfg(windows)]
use win::Keys;

/// The Wayland virtual keyboard, else the GNOME/KDE portal; XTest in an X11 session.
#[cfg(target_os = "linux")]
enum Keys {
    Wayland(wayland::Keys),
    X11(Box<crate::x11::Keys>),
    Portal(crate::portal::Keys),
}

#[cfg(target_os = "linux")]
impl Keys {
    fn new() -> Result<Self, String> {
        if crate::x11::session() {
            return crate::x11::Keys::new().map(|keys| Self::X11(Box::new(keys)));
        }
        match wayland::Keys::new() {
            Ok(keys) => Ok(Self::Wayland(keys)),
            Err(e) if crate::portal::session() => crate::portal::Keys::new()
                .map(Self::Portal)
                .map_err(|portal| format!("{e}; {portal}")),
            Err(e) => Err(e),
        }
    }

    fn paste(&mut self) -> Result<(), String> {
        match self {
            Self::Wayland(keys) => keys.paste(),
            Self::X11(keys) => keys.paste(),
            Self::Portal(keys) => keys.paste(),
        }
    }

    fn enter(&mut self) -> Result<(), String> {
        match self {
            Self::Wayland(keys) => keys.enter(),
            Self::X11(keys) => keys.enter(),
            Self::Portal(keys) => keys.enter(),
        }
    }

    fn backspace(&mut self) -> Result<(), String> {
        match self {
            Self::Wayland(keys) => keys.backspace(),
            Self::X11(keys) => keys.backspace(),
            Self::Portal(keys) => keys.backspace(),
        }
    }

    fn delete_word(&mut self) -> Result<(), String> {
        match self {
            Self::Wayland(keys) => keys.delete_word(),
            Self::X11(keys) => keys.delete_word(),
            Self::Portal(keys) => keys.delete_word(),
        }
    }
}

use crate::text::Edit;
use std::time::Duration;

// apps fetch the clipboard asynchronously after the shortcut; restoring sooner pastes the old text
const RESTORE_AFTER: Duration = Duration::from_millis(300);

pub struct Paster {
    // must outlive the paste: on Wayland the owning process serves the clipboard
    clipboard: arboard::Clipboard,
    keys: Option<Keys>,
}

impl Paster {
    pub fn new() -> Result<Self, String> {
        let clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
        let mut paster = Self {
            clipboard,
            keys: None,
        };
        paster.find_keys();
        Ok(paster)
    }

    // tried again before each edit: on macOS the permission may come while the app runs
    fn find_keys(&mut self) {
        if self.keys.is_none() {
            self.keys = Keys::new()
                .inspect_err(|e| log::warn!("cannot send the paste shortcut: {e}"))
                .ok();
        }
    }

    /// Returns false when the text is only on the clipboard and the user must paste it.
    pub fn apply(&mut self, edit: &Edit) -> Result<bool, String> {
        self.find_keys();
        if edit.delete > 0 || edit.delete_words > 0 {
            let Some(keys) = &mut self.keys else {
                return Ok(false);
            };
            for _ in 0..edit.delete {
                keys.backspace()?;
            }
            for _ in 0..edit.delete_words {
                keys.delete_word()?;
            }
        }
        match edit.text.as_str() {
            "" => Ok(true),
            text => self.paste(text),
        }
    }

    fn paste(&mut self, text: &str) -> Result<bool, String> {
        // ponytail: only text is restored; an image on the clipboard is lost
        let previous = self.clipboard.get_text().ok();
        let Some(keys) = &mut self.keys else {
            self.clipboard.set_text(text).map_err(|e| e.to_string())?;
            return Ok(false);
        };
        // line breaks are typed as Enter, like a person would; a pasted one did not show in testing
        for (i, line) in text.split('\n').enumerate() {
            if i > 0 {
                keys.enter()?;
            }
            if !line.is_empty() {
                self.clipboard.set_text(line).map_err(|e| e.to_string())?;
                keys.paste()?;
                // the next clipboard change or key waits until the app has fetched this text
                std::thread::sleep(RESTORE_AFTER);
            }
        }
        if let Some(previous) = previous {
            let _ = self.clipboard.set_text(previous);
        }
        Ok(true)
    }
}

impl Paster {
    #[cfg(target_os = "linux")]
    pub fn command(
        &mut self,
        focus: &crate::editing::Focus,
        request: &str,
        recent: &str,
    ) -> Result<(), String> {
        use arboard::{ClearExtLinux, GetExtLinux, LinuxClipboardKind::Primary};
        let Some(Keys::Wayland(keys)) = self.keys.as_mut() else {
            return Err("Commands require a Wayland keyboard".into());
        };
        // Require a fresh primary selection. Never use an unrelated clipboard value.
        let mut select = |range: Option<(usize, usize)>| -> Result<String, String> {
            focus.check()?;
            self.clipboard
                .clear_with()
                .clipboard(Primary)
                .map_err(|e| e.to_string())?;
            match range {
                Some((skip, count)) => keys.select_from_end(skip, count)?,
                None => keys.select_line()?,
            }
            std::thread::sleep(Duration::from_millis(100));
            focus.check()?;
            let mut result = self.clipboard.get().clipboard(Primary).text();
            if result.is_err() {
                std::thread::sleep(Duration::from_millis(150));
                focus.check()?;
                result = self.clipboard.get().clipboard(Primary).text();
            }
            if range.is_none() || result.is_err() {
                keys.end()?;
            }
            result.map_err(|_| "Could not read the selection in this app".into())
        };
        let line = select(None)?;
        let recent = if line.ends_with(recent) { recent } else { "" };
        let plan = crate::editing::Plan::request(request, recent, &line)
            .ok_or("No clear edit on this line")?;
        let count = plan.end - plan.start;
        let range = Some((line.chars().count() - plan.end, count));
        let selected = select(range)?;
        if !selected
            .chars()
            .eq(line.chars().skip(plan.start).take(count))
        {
            keys.end()?;
            return Err("Selection changed · command cancelled".into());
        }
        focus.check()?;
        match plan.replacement.as_deref() {
            Some("") => keys.backspace(),
            Some(text) => self.paste(text).map(|_| ()),
            None => Ok(()),
        }
    }

    #[cfg(not(target_os = "linux"))]
    pub fn command(&mut self, _: &crate::editing::Focus, _: &str, _: &str) -> Result<(), String> {
        Err("Commands require Niri".into())
    }
}
