# Eckermann laptop trial

This private lab folder includes a read-only planning benchmark and twelve editing exercises. It can run with networking disabled after dependencies are installed. Use a folder you built yourself or obtained from a trusted source. The scripts are executable code. The local checksum list can detect damaged files and cannot authenticate the folder.

## One-time setup

Use Python 3.11 or newer with Tkinter. Run the following in a terminal in the folder containing this file. Keep the weights and sample files together.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install numpy pillow onnxruntime tokenizers
.venv/bin/python -c 'import tkinter'
```

On an Apple silicon machine, use a native arm64 Python. The timing report includes the detected machine architecture.

## Try a command

```sh
.venv/bin/python -B lab/workflow_practice.py --bundle . --lang en
```

Use `--lang da` for Danish labels. Each exercise shows a document before and after a change. Describe the change in your own words, in English or Danish. Type into the field or dictate using your usual tool. Press Return to check the plan and Return again to advance. Escape closes the window.

If the planner asks for table dimensions, give just the number of rows and columns. Press Return to submit your answer. The exercise counts both turns together. Skipping the answer counts as a pause. You can take your time on the fixed screenshots. The separate live desktop expires questions after 30 seconds.

The planner sees the starting words, any indicated recent insertion and your command. The score counts exact matches with a sequence verified in a disposable Linux editor. A different sequence could work too. These are positive tasks and cannot establish how reliably the planner refuses unrelated requests. No actions run on the laptop.

The exercise reads no microphone, screen or clipboard. The app you use for dictation retains its own settings. Nothing is saved by the practice window unless you explicitly add `--save-phrases answers.jsonl`. That option creates a new file containing verbatim commands and any answers to questions. Only include examples you want to keep. To score that file again, use `--review answers.jsonl` in place of the save option.

## Measure the planner

```sh
.venv/bin/python -B lab/workflow_bench.py --bundle . --repeat 30
```

This tests CPU planning and static checks with word boxes already available. It reports process memory, startup time and median and 95th percentile latency in milliseconds. It excludes speech recognition, screen capture, editor response and input dispatch. The optional `--ocr` mode also reads pixels and needs tesserocr with English and Danish trained data.

Keep the folder private. It contains derived model assets including the [multilingual sentence encoder](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). See the [experiment data guide](https://github.com/bhark/eckermann/blob/feat/computer-use-lab/bench/computer-use/WORKFLOW_DATA.md) for sources and terms.
