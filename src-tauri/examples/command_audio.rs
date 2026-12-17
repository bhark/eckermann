//! Transcribe a spoken instruction without applying dictation edits.
//! command_audio da|en MODEL.bin VAD.bin FILE.wav|--mic|--stream [--cpu] [--short-context]
#[path = "common/wav.rs"]
mod wav;

use eckermann_lib::{audio::Recorder, lang::Language, stt::Stt};
use std::io;
use std::path::Path;
use whisper_rs::DtwModelPreset;

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [lang, model, vad, input, flags @ ..] = args.as_slice() else {
        return Err("expected da|en MODEL VAD WAV|--mic|--stream".into());
    };
    let profile = match lang.as_str() {
        "da" => Language::Da,
        "en" => Language::En,
        _ => return Err("unknown language".into()),
    }
    .profile();
    if flags.iter().any(|f| f != "--cpu" && f != "--short-context") {
        return Err("unknown speech option".into());
    }
    let short = flags.iter().any(|f| f == "--short-context");
    if short && input != "--stream" {
        return Err("short context is only available for streamed commands".into());
    }
    let model = Path::new(model);
    let mut stt = if flags.iter().any(|f| f == "--cpu") {
        let preset = match model.file_name().and_then(|s| s.to_str()) {
            Some("ggml-tiny-q8_0.bin") => DtwModelPreset::Tiny,
            Some("ggml-base-q8_0.bin") => DtwModelPreset::Base,
            Some("ggml-small-q8_0.bin") => DtwModelPreset::Small,
            _ => DtwModelPreset::LargeV3Turbo,
        };
        Stt::load_cpu(model, Path::new(vad), profile, preset)?
    } else {
        Stt::load(model, Path::new(vad), profile)?
    };
    if input == "--stream" {
        return stream(stt, Path::new(vad), short);
    }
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

/// Keep capture independent of recognition. Key edges split the audio before
/// the hold duration is known, so a quick speaker never loses the first word.
fn stream(mut stt: Stt, vad: &Path, short: bool) -> Result<(), String> {
    use eckermann_lib::stt::Vad;
    use std::sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    };
    use std::time::Duration;

    let mut vad = Vad::load(vad)?;
    let recorder = Recorder::new(|_| {});
    let (keys, events) = mpsc::channel();
    struct Reading {
        kind: &'static str,
        pcm: Vec<f32>,
        id: u64,
        turn: u64,
        preview: Option<Arc<AtomicBool>>,
        context: String,
        compare: bool,
    }
    let (jobs, readings) = mpsc::channel::<Reading>();
    let mut stale = Arc::new(AtomicBool::new(false));
    std::thread::spawn(move || {
        for line in io::stdin().lines().map_while(Result::ok) {
            if keys.send(line).is_err() {
                break;
            }
        }
    });
    let worker = std::thread::spawn(move || {
        for Reading {
            kind,
            pcm,
            id,
            turn,
            preview,
            context,
            compare,
        } in readings
        {
            let words = if compare {
                match stt.transcribe_command(&pcm, "", short) {
                    Ok((first, scores)) => {
                        let alternative = stt.transcribe(&pcm, &context).unwrap_or_default();
                        println!(
                            "{}",
                            serde_json::json!({"kind":kind,"text":first,"alternative":alternative,"scores":scores,"id":id,"turn":turn})
                        );
                        continue;
                    }
                    Err(err) => Err(err),
                }
            } else if let Some(abort) = preview {
                if abort.load(Ordering::SeqCst) {
                    continue;
                }
                stt.preview(&pcm, "", &abort).map(|s| (s, Vec::new()))
            } else if kind == "command" {
                stt.transcribe_command(&pcm, &context, short)
            } else {
                stt.transcribe(&pcm, &context).map(|s| (s, Vec::new()))
            };
            match words {
                Ok((words, scores)) => println!(
                    "{}",
                    serde_json::json!({"kind":kind,"text":words,"scores":scores,"id":id,"turn":turn})
                ),
                Err(_) if kind == "preview" => {}
                Err(err) => println!(
                    "{}",
                    serde_json::json!({"kind":"error","text":err,"id":id,"turn":turn})
                ),
            }
        }
    });
    let mut pcm = Vec::new();
    let mut active = false;
    let mut held = false;
    let mut previewed = 0;
    let mut id = 0;
    let mut turn = 0;
    println!(r#"{{"kind":"ready"}}"#);
    loop {
        let signal = match events.recv_timeout(Duration::from_millis(80)) {
            Ok(msg) => msg,
            Err(mpsc::RecvTimeoutError::Disconnected) => break,
            Err(_) => String::new(),
        };
        if active {
            pcm.extend(recorder.drain());
        }
        let mut flush = None;
        let mut comparison = None;
        match signal.as_str() {
            line if !active && line.starts_with("wav\t") => {
                let (path, context) = line[4..].split_once('\t').unwrap_or((&line[4..], ""));
                let samples = wav::read_16k_mono(path)?;
                jobs.send(Reading {
                    kind: "command",
                    pcm: samples,
                    context: context.chars().take(240).collect(),
                    compare: false,
                    id,
                    turn,
                    preview: None,
                })
                .map_err(|e| e.to_string())?;
            }
            "start" if !active => {
                recorder.start(None)?;
                active = true;
                id += 1;
            }
            "down" if active && !held => {
                turn += 1;
                flush = Some("dictation");
                held = true;
                previewed = 0;
            }
            line if held && (line == "release" || line.starts_with("release\t")) => {
                stale.store(true, Ordering::SeqCst);
                comparison = line.strip_prefix("release\t");
                flush = Some("command");
                held = false;
            }
            "stop" | "abort" if active => {
                stale.store(true, Ordering::SeqCst);
                pcm.extend(recorder.stop());
                if !held && signal == "stop" {
                    flush = Some("dictation");
                } else {
                    pcm.clear();
                }
                active = false;
                held = false;
            }
            "quit" => break,
            "" if held && pcm.len() >= 480_000 => {
                stale.store(true, Ordering::SeqCst);
                recorder.stop();
                println!(r#"{{"kind":"error","text":"Command exceeded 30 seconds"}}"#);
                active = false;
                held = false;
                pcm.clear();
            }
            "" if held && pcm.len() >= previewed + 12_800 => {
                previewed = pcm.len();
                // A later hold must never reactivate a cancelled preview.
                stale.store(true, Ordering::SeqCst);
                stale = Arc::new(AtomicBool::new(false));
                jobs.send(Reading {
                    kind: "preview",
                    pcm: pcm.clone(),
                    context: String::new(),
                    compare: false,
                    id,
                    turn,
                    preview: Some(stale.clone()),
                })
                .map_err(|e| e.to_string())?;
            }
            "" if active && !held && pcm.len() >= 8000 => {
                let (ranges, talking) = vad.listen(&pcm)?;
                if !talking && ranges.last().is_some_and(|r| pcm.len() - r.end > 7200)
                    || pcm.len() >= 320_000
                {
                    flush = Some("dictation");
                } else if !talking && ranges.is_empty() && pcm.len() > 16_000 {
                    pcm.drain(..pcm.len() - 8000);
                }
            }
            _ => {}
        }
        if let Some(kind) = flush {
            if pcm.len() >= 1600 || kind == "command" {
                jobs.send(Reading {
                    kind,
                    pcm: std::mem::take(&mut pcm),
                    context: comparison.unwrap_or_default().chars().take(240).collect(),
                    compare: comparison.is_some(),
                    id,
                    turn,
                    preview: None,
                })
                .map_err(|e| e.to_string())?;
            } else {
                pcm.clear();
            }
        }
    }
    stale.store(true, Ordering::SeqCst);
    drop(jobs);
    worker
        .join()
        .map_err(|_| "speech worker failed".to_string())
}
