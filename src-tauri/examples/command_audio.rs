//! Transcribe a spoken instruction without applying dictation edits.
//! command_audio da|en MODEL.bin VAD.bin FILE.wav|--mic
#[path = "common/wav.rs"]
mod wav;

use eckermann_lib::{audio::Recorder, lang::Language, stt::Stt};
use std::io;
use std::path::Path;

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [lang, model, vad, input] = args.as_slice() else {
        return Err("expected da|en MODEL VAD WAV|--mic".into());
    };
    let profile = match lang.as_str() {
        "da" => Language::Da,
        "en" => Language::En,
        _ => return Err("unknown language".into()),
    }
    .profile();
    let mut stt = Stt::load(Path::new(model), Path::new(vad), profile)?;
    let samples = if input == "--mic" {
        let recorder = Recorder::new(|_| {});
        recorder.start(None)?;
        eprintln!("Listening. Press Enter to finish.");
        io::stdin()
            .read_line(&mut String::new())
            .map_err(|e| e.to_string())?;
        recorder.stop()
    } else {
        wav::read_16k_mono(input)?
    };
    let words = stt.transcribe(&samples, "")?;
    if words.trim().is_empty() {
        return Err("No speech detected".into());
    }
    println!("{}", serde_json::json!({ "instruction": words }));
    Ok(())
}
