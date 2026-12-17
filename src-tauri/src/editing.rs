//! Opt-in Niri command preview. The planner can propose a text range, never arbitrary keys.
use crate::text::Edit;
use std::time::{Duration, Instant};

pub fn enabled() -> bool {
    cfg!(target_os = "linux")
        && std::env::var_os("NIRI_SOCKET").is_some()
        && std::env::var_os("ECKERMANN_COMMAND_PLANNER").is_some()
}

#[derive(Clone, Debug, PartialEq, serde::Deserialize)]
pub struct Focus {
    id: u64,
    focus_timestamp: serde_json::Value,
}

impl Focus {
    pub fn current() -> Option<Self> {
        if !enabled() {
            return None;
        }
        let output = std::process::Command::new("niri")
            .args(["msg", "--json", "focused-window"])
            .output()
            .ok()?;
        let focus: Self = serde_json::from_slice(&output.stdout).ok()?;
        (!focus.focus_timestamp.is_null()).then_some(focus)
    }

    pub fn check(&self) -> Result<(), String> {
        if Self::current().as_ref() != Some(self) {
            return Err("Window changed · command cancelled".into());
        }
        Ok(())
    }
}

#[derive(Default)]
pub struct Recent {
    focus: Option<Focus>,
    text: String,
    updated: Option<Instant>,
}

impl Recent {
    pub fn begin(&mut self) {
        *self = Self {
            focus: Focus::current(),
            ..Self::default()
        };
    }

    pub fn record(&mut self, edit: &Edit) {
        if self.focus.is_none() {
            return;
        }
        if edit.delete_words != 0 || edit.delete > self.text.chars().count() {
            *self = Self::default();
            return;
        }
        edit.apply(&mut self.text);
        if self.text.chars().count() > 512 || self.text.contains('\n') {
            *self = Self::default();
        } else {
            self.updated = Some(Instant::now());
        }
    }

    pub fn get(&self, focus: &Focus) -> &str {
        if self.focus.as_ref() == Some(focus)
            && self
                .updated
                .is_some_and(|t| t.elapsed() < Duration::from_secs(60))
        {
            &self.text
        } else {
            ""
        }
    }
}

#[cfg(target_os = "linux")]
#[derive(Debug, serde::Deserialize)]
pub struct Plan {
    pub start: usize,
    pub end: usize,
    pub replacement: Option<String>,
}

#[cfg(target_os = "linux")]
impl Plan {
    pub fn request(request: &str, recent: &str, line: &str) -> Result<Self, &'static str> {
        use std::{
            io::Write,
            process::{Command, Stdio},
        };
        let mut child = Command::new("timeout")
            .args(["5", "python3"])
            .arg(std::env::var_os("ECKERMANN_COMMAND_PLANNER").ok_or("Command planner disabled")?)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|_| "Could not start the command planner")?;
        let input = serde_json::json!({"request":request,"recent":recent,"line":line});
        let sent = writeln!(child.stdin.take().expect("piped stdin"), "{input}");
        let output = child
            .wait_with_output()
            .map_err(|_| "Command planner failed")?;
        if output.status.code() == Some(124) {
            return Err("Command planner timed out");
        }
        if sent.is_err() || !output.status.success() {
            return Err("Command planner failed");
        }
        Self::decode(&output.stdout, request, recent, line)
    }

    fn decode(
        output: &[u8],
        request: &str,
        recent: &str,
        line: &str,
    ) -> Result<Self, &'static str> {
        let plan = serde_json::from_slice::<Option<Self>>(output)
            .map_err(|_| "Invalid response from the command planner")?
            .ok_or("The line editor couldn't match this request")?;
        plan.valid(request, recent, line)
            .then_some(plan)
            .ok_or("Could not verify the proposed edit")
    }

    fn valid(&self, request: &str, recent: &str, line: &str) -> bool {
        let length = line.chars().count();
        if self.start >= self.end || self.end > length || length > 512 {
            return false;
        }
        match self.replacement.as_deref() {
            None => true,
            Some("") => {
                !recent.trim().is_empty()
                    && self.end == length
                    && line.chars().skip(self.start).eq(recent.chars())
            }
            Some(text) => {
                text.len() <= 120
                    && request.contains(text)
                    && text.chars().all(|c| c.is_alphanumeric() || c == ' ')
            }
        }
    }
}

#[cfg(all(test, target_os = "linux"))]
mod tests {
    use super::*;

    #[test]
    fn distinguish_no_plan_from_invalid_output_without_echoing_content() {
        let error = |bytes: &[u8]| Plan::decode(bytes, "private", "", "private").unwrap_err();
        assert_eq!(
            error(b"null"),
            "The line editor couldn't match this request"
        );
        assert_eq!(
            error(b"private"),
            "Invalid response from the command planner"
        );
        assert_eq!(
            error(br#"{"start":0,"end":99}"#),
            "Could not verify the proposed edit"
        );
    }

    #[test]
    fn restrict_mutations_to_literal_replacements_and_exact_recent_suffix() {
        let mut plan = Plan {
            start: 2,
            end: 6,
            replacement: Some(String::new()),
        };
        assert!(plan.valid("Undo", "Oslo", "å Oslo"));
        assert!(!plan.valid("Undo", "Oslo", "å Oslo!"));
        assert!(!plan.valid("Undo", "", "å Oslo"));
        plan.replacement = Some("Berlin".into());
        assert!(plan.valid("Change Oslo to Berlin", "", "å Oslo"));
        assert!(!plan.valid("Select Oslo", "", "å Oslo"));
        plan.replacement = Some("Berlin\n".into());
        assert!(!plan.valid("Berlin\n", "", "å Oslo"));
        plan.end = usize::MAX;
        assert!(!plan.valid("Berlin", "", "å Oslo"));
    }
}
