# Spoken computer control lab

**Current status.** [General desktop control](CONTROL.md) remains unreliable in disposable desktops. The [Niri preview](#niri-desktop-preview) is a separate, narrow editor. Its results cannot establish general computer control.

Try an arbitrary instruction in a disposable Linux desktop. The controller gets the command, recent dictation, screenshots and a short action history. It can operate the keyboard and pointer, paste literal text, wait, ask a question or finish. There is no command dictionary or application-specific editing API. [Results and rollout decision](RESULTS.md).

The disposable desktop experiment is independent of Eckermann's normal dictation process. It cannot be pointed at the host display. Each trial starts a fresh Xvfb screen, Openbox and an application inside Bubblewrap with private process and network namespaces, a temporary home and a private clipboard. The guest sees the read-only Nix store and the guest script. It receives input over a pipe. Application-specific setup and scoring stay on the guest side. The local inference processes and optional speech capture run outside the guest. Only use trusted weights and software. The optional localization worker imports pinned checkpoint code on the host.

See [training and evaluation](LEARNING.md) for the compact controller, verifier, new test suites and timing runs. The trained controller still frequently makes the wrong edit and reports completion.

See [editing visible words](DOCUMENTS.md) for the opt-in document adapters, screen reading, bilingual editing trials and speech checks.

For the newer CPU-only planner, see [spoken editing workflows](WORKFLOWS.md) and [the data guide](WORKFLOW_DATA.md). The workflow experiment includes multi-step Writer edits and follow-up corrections to dictation. See [measured editing and speech results](WORKFLOW_RESULTS.md) or [try the local laptop exercises](LAPTOP.md).

## Niri desktop preview

The opt-in desktop build runs commands inside Eckermann. Its normal recorder, language, recognizer, paste queue and overlay serve both modes. On Niri, set `ECKERMANN_COMMAND_PLANNER` to the absolute path of `live_command.py` **only when you intend to edit real documents**. Use the Python environment from `shell.nix`, the local small-role and verifier weights, and a dictation binding without Shift. The registered command shortcut adds Shift to that binding.

With F2 assigned, tap F2 to dictate. Tap Shift+F2 to switch to a command, or to start one while idle. Say “Change Oslo to Berlin” or “Select Friday” with the word on the current line. Tap Shift+F2 again to apply or F2 to cancel. A command times out after 20 seconds. To try “Undo what I just dictated”, keep the cursor at the end of a short dictation and ask within a minute.

The preview uses End and Shift+Home to read the current line through the Wayland primary selection. It changes that selection and moves the caret. It needs an editor that publishes selected text. The local planner receives the command, line and matching recent dictation. It can propose one selection, one literal replacement or removal of the exact last dictation. The app checks focus and selected text before editing. The same window can contain multiple tabs or fields, so stay in the target field until the overlay clears. Use a disposable document for testing. The screenshot and multi-step controls below remain confined to the lab.

If F2 opens the microphone briefly and the process exits, check the app log for `ErrorOutOfDeviceMemory`. The speech model loads on first use. On a dual-GPU NixOS machine with an Intel integrated GPU, the following launch settings keep the preview off a busy discrete GPU. Check that the Intel driver file exists and use these variables only for the preview process.

```sh
VK_DRIVER_FILES=/run/opengl-driver/share/vulkan/icd.d/intel_icd.x86_64.json \
GGML_VK_ALLOW_SYSMEM_FALLBACK=1 /data/eckermann/computer-use/target/release/eckermann
```

## Start here

Use Linux with Nix, user namespaces, Python 3.11+, curl, a writable `/data/eckermann/computer-use` and a multimodal `llama-server` on PATH. The test machine used llama.cpp build 12977, commit `1579b02`. The decision modes need its `/v1/systemone` endpoint. Check available backends with `llama-server --list-devices`. The default GPU is CUDA0 and uses nvidia-smi for memory readings. Pass `--device cpu` for eight CPU threads and a CPU vision encoder.

From the repository root, download only the desired models and enter the lab shell.

```sh
cd bench/computer-use
python3 fetch.py holo
nix-shell shell.nix
LAB_DESKTOP=1 python3 -m unittest -v
python3 lab.py --lang en --cases basic01 --text 'Click Save' --trace
python3 lab.py --lang da --cases edit01 --text 'Fjern det sidste afsnit' --video --trace
```

Open `live.html` in the printed run directory while a traced trial runs. Open `replay.html` to step through the frames with the arrow keys. The slider follows planner steps. The JSON lines also contain pointer substeps and decision scores. Ctrl+C interrupts the run and disposes of the desktop. Each command has a 30-step limit, a three-minute deadline and repetition checks.

Traces are opt-in. They include screenshots, transcriptions, action text, application state and logs. Custom commands without `--trace` leave timing and outcome metadata only in the run directory. The console may still show text. The helper does not save microphone audio. Use synthetic data for experiments. Nothing requires a remote inference service. The runner starts offline servers on loopback with per-run credentials and bypasses HTTP proxies.

## Speak a command

Build the example from the repository root. It uses Eckermann's recorder, language profiles, VAD and speech recognizer. Single commands load the helper once per utterance. The focused window keeps the speech model loaded.

```sh
export D=/data/eckermann/computer-use
export CARGO_HOME=$D/cargo CARGO_TARGET_DIR=$D/target
python3 bench/computer-use/fetch.py speech
nix-shell bench/computer-use/audio.nix --run 'cargo build --locked --release --manifest-path src-tauri/Cargo.toml --example command_audio'
cd bench/computer-use
nix-shell shell.nix
python3 lab.py --lang en --dictate --mic --video --trace
```

Press Enter to end dictation, then speak the instruction when prompted and press Enter again. The first utterance is pasted in a blank Mousepad document, then included as recent context. For a repeatable starting point, supply `--dictate 'The river is wide.'` or choose a fixture such as `--cases edit01` instead. Use `--wav FILE` for a 16 kHz mono command or `--text 'Undo what I just dictated'` to bypass speech. Clarifications take microphone input in mic mode and terminal input otherwise. Custom commands are unscored.

For scored speech trials, use `--wav-dir DIR` with a recording named `CASE-LANG.wav` for each selected trial. For example, `--cases basic01 --lang da --wav-dir DIR` uses `DIR/basic01-da.wav`. Keep the corresponding text run as the control.

### Try the focused lab window

After building the speech example, run `python3 session.py --lang da` in the lab shell on a graphical Linux desktop. It expects the `policy-intent-1` adapter described in [training](LEARNING.md). Use `--model policy-mixed-1` for the preceding adapter, `--model tiny` with the original 0.8B model, or `--device cpu` for CPU controller inference. Use synthetic text in this disposable editor. Closing the window discards the document.

1. Tap F2 to start dictating. The editor pastes each recognized phrase.
2. Hold F2 while speaking a command. Audio switches at key-down. Release after at least 300 ms to submit the command and resume capture. The worker queues subsequent phrases during the edit. If the controller asks a question, hold again to answer. A paused edit holds subsequent dictation until a command completes or the session resets.
3. Tap F2 again to stop. Escape, a click in the window, another key or focus loss cancels outstanding input. A recognized standalone “stop”, “cancel” or “afbryd” during a pending command cancels the session too. Recognition can lag. Cancellation cannot reverse an input already sent.

Change the key or hold duration with `--key F8 --hold-ms 450`. The binding works only inside this window. The controller starts loading at key-down and unloads after 60 seconds without jobs. GPU mode can prepare a first action from interim recognition. It can only dispatch after release if the final request, recent text, screen and pointer still match. The viewer samples up to 15 times per second while changing, slows when stable and stops background capture when off.

Try `python3 session.py --lang da --memory` to include recent turns in follow-up commands. Dictate “Vi tager toget til Paris”, then hold for “Markér hele dokumentet” and hold again for “Behold ordene og tilføj et punktum”. The worker keeps up to four turns with small before and after images in RAM. The controller receives short request and action summaries, the reported outcome and the location of visible changes. An outcome of done is the controller's own assessment. Stopping, cancelling or starting another session clears this history. No screenshots are written by the window.

## Reproduce the comparison

Run commands inside the lab shell. The manifest includes upstream revisions, SHA-256 digests for large files and Git blob IDs for small ones. Fetch only the models being compared. Downloads and run artifacts stay under the project data directory.

```sh
python3 fetch.py tiny holo owl large d1
for model in tiny holo owl large
do
  python3 lab.py --model "$model" --width 960 --frames 1 --trace
done
python3 lab.py --model holo --width 960 --frames 1 --split held --trace
python3 lab.py --model holo --mode lead --width 960 --frames 1 --split held --trace
python3 report.py /data/eckermann/computer-use/runs/* --by category lang
```

Pass specific run directories to the report to avoid counting repeated trials. Each scenario has an English and Danish instruction on the same desktop. The default development split has 40 scenarios. The fixed holdout has 20. Explicit `--cases` overrides the split. See [the corpus](cases.py) for all 60 scenarios. The two versions of the table request distinguish an ambiguous cell count from a specified row count.

The default screen is 1920×1080 with up to three 1280×720 observations and eight recent actions. Compare `--width 960`, `1280` or `1920` and `--frames 1`, `2` or `3`. With `--video`, the guest is sampled during inference. Frames with no significant change are collapsed and a changed screen invalidates a pending action. `--detail` adds a native-resolution crop of a small changed region for reading. Coordinates always refer to the full screen. This is a sampled visual loop, so transient or tiny changes can be missed.

| Mode | Experiment |
| --- | --- |
| solo | A constrained vision-language planner chooses one action per observation. |
| stages | A 2B planner splits the request once. A trained controller handles each goal using live video. |
| tools | The planner sees prior actions as function calls. A missing or ambiguous call fails closed. |
| judge | The planner proposes up to three actions. Liquid d1 checks each remaining proposal against a fresh frame. |
| lead | d1 chooses among a small set of common actions, waiting, completion and returning to the general planner. |
| visual | A CPU ONNX worker also predicts the target box for clicks in the same pass. |
| pointer | The planner delegates a described gesture to Dexter using fresh frames and cursor state. |
| verify | A trained visual verifier checks each transition. It can pause or stop the controller. |
| guard | A proposal verifier checks the current frame and proposed input before dispatch. It pauses on rejection or low confidence. Both tested variants blocked useful edits and stay off in the window. |

Decision modes replan below `--threshold` (default 0.85). The threshold is experimental. It does not certify that an action is safe. For precision comparisons, fetch and select `holo-q3`, `holo-q5` or `holo-q8`. Plain `holo` is Q4_K_M. The projector stays at Q8.

## Optional workers

Install uv and Git. The pointer worker uses the pinned Dexter inference code and its environment, without installing the host input driver. The visual worker reuses this Python environment with a separate Transformers and ONNX Runtime installation. The setup below assumes the lab directory and an empty downloads checkout.

```sh
export D=/data/eckermann/computer-use
export UV_CACHE_DIR=$D/downloads/uv-cache UV_PYTHON_INSTALL_DIR=$D/downloads/python
export HF_HOME=$D/downloads/hf
python3 fetch.py dexter d1-2B-ONNX
git clone https://github.com/Steelman-Labs/dexter.git "$D/downloads/dexter"
git -C "$D/downloads/dexter" checkout 4ae13201211fb2ac680aef82701916a2ed51f4e5
(
  cd "$D/downloads/dexter/src/server"
  nix-shell -p python313 --run 'uv sync --frozen --no-dev --no-install-package evdev --python $(which python3)'
)
uv pip install --python "$D/downloads/dexter/src/server/.venv/bin/python" --target "$D/downloads/box519" transformers==5.19.0 onnxruntime==1.32.0
python3 lab.py --mode pointer --cases basic01 --trace
python3 lab.py --mode visual --device cpu --cases basic01 --trace
```

For the independent reference comparison, fetch `d1-2B` as well. Run this from the lab shell with an existing screenshot.

```sh
python3 fetch.py d1-2B
PYTHONPATH="$D/downloads/box519" LD_LIBRARY_PATH="$POINTER_LIBS" HF_HUB_OFFLINE=1 \
  "$D/downloads/dexter/src/server/.venv/bin/python" boxes.py SCREEN.jpg \
  'Where is the Save button?' 'Where is the Name input field?' 'Where is the Delete button?'
```
