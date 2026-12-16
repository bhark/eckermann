# Training and testing a local controller

The [experiment results](RESULTS.md) describe the limits of these adapters. All training and grading use disposable desktops. No training script needs personal documents or microphone input. The deployed dictation path has no dependency on these experiments.

## Prepare the lab

Follow [the shell, speech example and optional worker setup](README.md) through creation of the Python environment and `box519`. The Dexter and d1 weights and inference commands are unnecessary for training. Run the following in `nix-shell shell.nix` from this directory. The fitted models and training frames stay under the project data directory. Training here used one 16 GB CUDA GPU with BF16 support.

```sh
export D=/data/eckermann/computer-use
export UV_CACHE_DIR=$D/downloads/uv-cache
python3 fetch.py tiny controller verifier speech
uv pip install --target "$D/downloads/fit" --no-deps \
  --python "$D/downloads/dexter/src/server/.venv/bin/python" \
  accelerate==1.16.0 gguf==0.19.0 ml-dtypes==0.7.0 onnx==1.23.2 \
  onnx-ir==1.2.0 onnxscript==0.7.2 peft==0.22.0 pyyaml==6.0.5 sentencepiece==0.2.3
git clone https://github.com/ggml-org/llama.cpp.git "$D/downloads/llama-src"
git -C "$D/downloads/llama-src" checkout add4be32f486fccc6fa992d6bb8ea4c70cb37340
```

## Collect, fit and export

The editor collector reuses isolated Mousepad instances. It varies text, window size, location and zoom. Each recording includes the state before every action, the final image and a deliberately damaged ending. The collector checks the document against the intended text, then checks that the damaged ending differs. A separate collector checks Writer document structure, Firefox form state and file manager contents. Repeating either collector skips accepted recordings and retries missing examples. Reduce worker count on smaller hosts.

```sh
python3 demonstrations.py --count 1000 --workers 10
bash learn.sh train.py --count 1000 --batch 8
bash learn.sh convert.py policy-1000-1
bash learn.sh verify.py --count 1000
bash learn.sh export_verifier.py

python3 demonstrations.py --count 10000 --workers 10
python3 applications.py
find "$D/learning" -name record.json | wc -l
find "$D/applications" -name record.json | wc -l
bash learn.sh train.py --count 10000 --batch 10
bash learn.sh convert.py policy-10000-1
bash learn.sh verify.py --count 10000
bash learn.sh train.py --mixed --count 10000 --batch 8
bash learn.sh convert.py policy-mixed-1
```

Check for 10,000 editor and 128 application records before comparing the full runs. Repeated training writes to the same adapter names. The editor generator has only 16 task templates. Both the text variety and the number of independent layouts are considerably smaller than the trajectory count.

The 0.8B controller learns a rank-16 LoRA adapter on language layers. Each prediction sees one 448×256 view, the instruction, recent dictation and up to eight past actions. Loss covers the next action and its terminator. The pilot uses every step. The larger run starts from the same base and samples one step per trajectory, both steps for undo, varied undo wording and 500 clarification examples. The mixed run continues the larger adapter with bilingual application examples and equal editor replay. The GGUF adapter loads over the Q4_K_M base with its Q8 projector.

The verifier uses frozen SigLIP 2 encoders and a five-class head trained on before and after crops, text and action. The training set includes repeated frames, requests with missing context and wrong instructions. Validation holds out whole records from the same generator. CPU inference uses quantized ONNX encoders and head. At confidence 0.85 or higher, a complete prediction ends the command and an incorrect, unchanged or uncertain prediction pauses it. Otherwise the controller decides again. The verifier is an experimental comparison and stays off in the window.

## Train on competing requests and recovery

Continue from the mixed adapter. Each group uses one document and insertion for 16 requests or starting conditions. These include an open file dialog, a pre-existing selection, a completed request, cancellation and a request that needs clarification. Collection checks both text and selection. Groups 0–127 supply training examples. Groups 128–159 stay separate for visual checks and verifier validation. Run the jobs sequentially on a 16 GB GPU to leave room for training.

```sh
python3 intentions.py --workers 14
bash learn.sh train.py --intentions --count 10000 --batch 7
bash learn.sh convert.py policy-intent-1
bash learn.sh verify.py --matched
python3 mistakes.py
bash learn.sh verify.py --mined
```

The controller trains on 4,608 matched steps, 800 replayed editor steps and 600 application steps. Some selected states include history from a select-all command. The first verifier learns which proposed inputs and resulting transitions suit competing requests. For a proposal it sees two copies of the current frame. The second variant adds actual wrong edits from the previous adapter, replayed in the training editor and checked for text damage. Each observed error contributes twelve copies each of a proposal and a transition. Both reuse the shared ONNX encoders.

## Compare the runs

```sh
for model in policy-1000-1 policy-10000-1 policy-mixed-1
do
  python3 lab.py --model "$model" --width 960 --split fresh --trace
done
python3 lab.py --model policy-mixed-1 --width 960 --split contrast --trace
python3 lab.py --model policy-mixed-1 --width 960 --split held --video --trace
bash learn.sh lab.py --model policy-mixed-1 --width 960 --split contrast \
  --mode verify --verifier 10000 --trace
recent=$(python3 -c 'from evaluation import FRESH; print(" ".join(k for k in FRESH if "recent" in k))')
bash learn.sh lab.py --model policy-10000-1 --width 960 --cases $recent \
  --mode verify --verifier 10000 --trace
python3 report.py "$D"/runs/*-policy-mixed-1-solo --by category lang
```

Use the printed run directories to select a single repetition. The fresh suite contains 120 scenarios with Danish and English instructions. The contrast suite repeats four documents with five different goals each. The scorer compares the observed state and stop condition, flags input before required clarification, consecutive undos and further input after an initial undo in single-undo probes. It cannot detect every side effect. A correct state with a pause counts as unfinished.

The blind suite adds 48 scenarios with new wording and documents. It checks missing targets, a displaced cursor, selections and open dialogs. Treat these cases as development data after inspecting the results. The gate checker requires all 376 trials from one configuration, rejects duplicates, and exits nonzero for missed targets. Collect the three new run directories in a fresh Bash array for each comparison.

```sh
runs=()
for split in fresh contrast blind
do
  log=$(mktemp)
  python3 lab.py --model policy-intent-1 --width 960 --split "$split" --trace | tee "$log"
  runs+=("$(head -n1 "$log")")
done
python3 report.py "${runs[@]}" --by category lang
python3 gates.py "${runs[@]}"
```

The visual audit sends no input. It measures agreement with the demonstrated first action for three instructions in three states. A different valid action still counts as a mismatch. Swapping rotates between the clean, selected and dialog views while keeping the request unchanged.

```sh
python3 sight.py --model policy-mixed-1
python3 sight.py --model policy-intent-1
for verifier in matched mined
do
  bash learn.sh lab.py --model policy-intent-1 --width 960 --split contrast \
    --mode guard --verifier "$verifier" --trace
done
```

## Measure resident speech and control

```sh
python3 latency.py --device CUDA0 --lang da --recent --synthetic
python3 latency.py --device CUDA0 --lang en --recent --synthetic
python3 latency.py --model policy-intent-1 --device CUDA0 --lang da --contrast --synthetic
python3 latency.py --model policy-intent-1 --device CUDA0 --lang en --contrast --synthetic
python3 latency.py --device cpu --threads 4 --synthetic
python3 latency.py --device cpu --threads 8 --synthetic
LAB_MODEL=1 LAB_WINDOW=1 LAB_DESKTOP=1 xvfb-run -a python3 -m unittest -v
```

The timing script prints JSON lines. The first line measures cold startup. Trial clocks start when a complete WAV is submitted to the resident helper and exclude recording duration, application startup and grading. The default three probes include one text-only control followed by spoken undo and Save. The recent subset uses speech throughout. Without `--synthetic`, provide 16 kHz mono files in `$D/speech/CASE-LANG.wav`. The CPU flag affects only the controller. Speech can still use Vulkan. Device memory deltas include unrelated activity. Per-process RSS includes the driver, controller and speech helper, and excludes the guest. Host and GPU allocations may overlap.

For the separate direct-audio experiment, use the same WAV files in both languages.

```sh
python3 fetch.py omni
python3 lab.py --model omni --cases basic01 edit02 --width 960 --frames 1 --trace
python3 lab.py --model omni --cases basic01 edit02 --width 960 --frames 1 \
  --direct-audio --wav-dir "$D/speech" --trace
```
