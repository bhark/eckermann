//! Replay Danish WAV files in real time through the dictation threads, without opening a
//! microphone, clipboard or window. Supply a warm-up clip first for warm-model comparisons.
//! cargo run --release --example latency -- [--trace] MODELS CLIP.wav [CLIP.wav ...]
//! Times are ms from the first speech detected by Silero to event or edit dispatch.
//! "retained" is when the first word of the final text appeared and stayed on the page.
//! Each JSON line includes the transcript. With --trace it also contains each preview
//! and page edit for bench/overlay.html. See bench/latency.py for a summary.

use eckermann_lib::{lang, models, punct, stt, text};
use pipeline::{Event, Pipeline};
use settings::Settings;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

// Use the application's scheduler, substituting only the devices.
#[allow(dead_code)]
#[path = "../src/pipeline.rs"]
mod pipeline;
#[allow(dead_code)]
#[path = "../src/settings.rs"]
mod settings;
#[allow(dead_code)]
#[path = "../src/ui.rs"]
mod ui;
#[path = "common/wav.rs"]
mod wav;

struct Replay {
    start: Instant,
    pcm: Vec<f32>,
    from: usize,
    doc: String,
    events: Option<Vec<(u128, serde_json::Value)>>,
    deleted: usize,
    pastes: Vec<u128>,
    first_words: Vec<String>,
    previews: Vec<u128>,
    preview: String,
}

static REPLAY: Mutex<Option<Replay>> = Mutex::new(None);

fn with_replay<T>(f: impl FnOnce(&mut Replay) -> T) -> T {
    f(REPLAY.lock().unwrap().as_mut().unwrap())
}

mod audio {
    use super::*;
    pub use eckermann_lib::audio::RATE;

    pub struct Recorder;

    impl Recorder {
        pub fn new(_: impl Fn(f32)) -> Self {
            Self
        }
        pub fn start(&self, _: Option<String>) -> Result<(), String> {
            with_replay(|r| r.start = Instant::now());
            Ok(())
        }
        pub fn drain(&self) -> Vec<f32> {
            with_replay(|r| {
                let samples = (r.start.elapsed().as_secs_f64() * RATE as f64) as usize;
                let end = samples.min(r.pcm.len());
                let pcm = r.pcm[r.from..end].to_vec();
                r.from = end;
                pcm
            })
        }
        pub fn stop(&self) -> Vec<f32> {
            self.drain()
        }
    }
}

mod paste {
    use super::*;

    pub struct Paster;

    impl Paster {
        pub fn new() -> Result<Self, String> {
            Ok(Self)
        }
        pub fn apply(&mut self, edit: &text::Edit) -> Result<bool, String> {
            with_replay(|r| {
                let at = r.start.elapsed().as_millis();
                r.pastes.push(at);
                r.deleted += edit.delete;
                edit.apply(&mut r.doc);
                if let Some(events) = &mut r.events {
                    events.push((at, serde_json::json!({"kind": "page", "value": r.doc})));
                }
                r.first_words.push(first_word(&r.doc));
            });
            // Match the clipboard hold in paste/mod.rs after dispatching each paste.
            for _ in edit.text.split('\n').filter(|line| !line.is_empty()) {
                std::thread::sleep(Duration::from_millis(300));
            }
            Ok(true)
        }
    }
}

fn first_word(text: &str) -> String {
    let word = text.split_whitespace().next().unwrap_or_default();
    eckermann_lib::commands::core(word)
}

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1).peekable();
    let trace = args.next_if(|arg| arg == "--trace").is_some();
    let args: Vec<_> = args.collect();
    let [models, _, ..] = args.as_slice() else {
        return Err("usage: latency [--trace] MODELS CLIP.wav ...".into());
    };
    let models = PathBuf::from(models);
    if let Some(file) = models::missing(&models, lang::Language::Da.profile()).first() {
        return Err(format!("missing or incomplete model file: {}", file.path));
    }
    let mut vad = stt::Vad::load(&models.join(models::VAD.path))?;
    let settings = Settings {
        language: lang::Language::Da,
        ..Settings::default()
    };
    let pipeline = Pipeline::new(models, Arc::new(Mutex::new(settings)), |ev| {
        if let Event::Notice(s) = &ev {
            eprintln!("{s}");
        }
        let mut replay = REPLAY.lock().unwrap();
        let Some(r) = replay.as_mut() else { return };
        let at = r.start.elapsed().as_millis();
        if let Some(events) = &mut r.events {
            events.push((at, serde_json::json!(ev)));
        }
        if let Event::Preview(s) = ev {
            if !s.is_empty() && s != r.preview {
                r.previews.push(at);
            }
            r.preview = s;
        }
    });
    for clip in &args[1..] {
        let pcm = wav::read_16k_mono(clip)?;
        let speech = vad.speech(&pcm)?;
        let Some(first) = speech.first() else {
            return Err(format!("no speech in {clip}"));
        };
        let pcm = pcm[first.start..speech.last().unwrap().end].to_vec();
        let length = Duration::from_secs_f64(pcm.len() as f64 / audio::RATE as f64);
        *REPLAY.lock().unwrap() = Some(Replay {
            start: Instant::now(),
            pcm,
            from: 0,
            doc: String::new(),
            events: trace.then(Vec::new),
            deleted: 0,
            pastes: Vec::new(),
            first_words: Vec::new(),
            previews: Vec::new(),
            preview: String::new(),
        });
        pipeline.start();
        std::thread::sleep(length);
        let stop = with_replay(|r| r.start.elapsed().as_millis());
        pipeline.stop();
        while pipeline.busy() {
            std::thread::sleep(Duration::from_millis(5));
        }
        let r = REPLAY.lock().unwrap().take().unwrap();
        let word = first_word(&r.doc);
        let from = r
            .first_words
            .iter()
            .rposition(|w| w != &word)
            .map_or(0, |i| i + 1);
        let retained = r.pastes.get(from).filter(|_| !word.is_empty());
        let mut result = serde_json::json!({
            "clip": clip, "stop": stop, "pastes": r.pastes, "previews": r.previews,
            "retained": retained, "deleted": r.deleted, "text": r.doc,
        });
        if let Some(events) = r.events {
            result["events"] = serde_json::json!(events);
            result["offset"] = serde_json::json!(first.start as f64 / audio::RATE as f64);
        }
        println!("{result}");
        // Allow the recording loop to go back to sleep before the next start.
        std::thread::sleep(Duration::from_millis(250));
    }
    Ok(())
}
