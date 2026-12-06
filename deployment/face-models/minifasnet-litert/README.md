# MiniFASNet V2 and V1SE as float32 LiteRT files (built by us)

The live-face check ("is this a real face, or a photo or a screen?") uses two small MiniFASNet models. The server
runs them as ONNX files (pinned in [`../../face-models.json`](../../face-models.json)). The phone app runs the
**same weights** converted to LiteRT (TensorFlow Lite) format. This folder holds those two converted files, the
exact script and tool versions that made them, and the evidence that they give the same answers as the ONNX files.

**These files were built by us** (owner, 1 December 2026, decision 14): on our own machine, from the pinned ONNX
files, with the conversion script and the pinned tools in this folder. The script and the method come from the
phone app's developer (public pull request #229, with credit below). Our rebuild gave different bytes from the
developer's files but the same answers, so we ship **our** files and **our** checksums.

## Files

| File | Bytes | SHA-256 |
|:--|--:|:--|
| `MiniFASNetV2_float32.tflite` | 1,751,068 | `a249a01fb3897efa914ebfe2ddd092f8a72d84bf330d5e64d881c171758c7952` |
| `MiniFASNetV1SE_float32.tflite` | 1,749,752 | `b0ddde56117bf7aa4514cd601642122b31d2f1f99630ad0536d0e5ceb36e2ef3` |
| `SHA256SUMS` | | the two lines above, for `sha256sum -c SHA256SUMS` |
| `convert.py` | | the conversion, with all network access blocked |
| `requirements.txt` | | exact versions, with hashes, of the converter and everything it imports |
| `LICENSE` | | the Apache License 2.0 text that covers the weights |

They were converted from these unmodified ONNX files (the same pins as in `face-models.json`):

| Source file | SHA-256 |
|:--|:--|
| `MiniFASNetV2.onnx` | `b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907` |
| `MiniFASNetV1SE.onnx` | `ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676` |

## Source, licence and credit

- **Model and weights:** MiniFASNet V2 and V1SE from Silent-Face-Anti-Spoofing by Minivision
  (`minivision-ai/Silent-Face-Anti-Spoofing` on GitHub), Apache License 2.0.
- **ONNX files:** the export by `yakhyo/face-anti-spoofing` on GitHub, release `weights`, Apache License 2.0. The
  licence file pinned in `face-models.json` (`LICENSE.minifasnet`, SHA-256 `c71d239d...0ab4`) has the same checksum
  as the standard, unmodified Apache License 2.0 text, so there are no extra terms. `LICENSE` in this folder is
  that same text (same SHA-256).
- **These .tflite files** are a format conversion of those weights and stay under Apache-2.0. Ship that licence
  with the app's notices, as for the ONNX files. The conversion tools (onnx2tf, TensorFlow, LiteRT, ONNX,
  ONNX Runtime) are build tools only and are listed in `docs/open-source.md`. The training data is not published
  (see `docs/decisions.md`).
- **Credit:** `convert.py`, `requirements.txt`, the method and the equivalence evidence below are the work of the
  phone app's developer (GitHub `bala11836`, with their agent), from pull request #229. We changed the expected
  checksums in `convert.py` to ours and its messages, and the `backports-strenum` pin in `requirements.txt`
  (below). Everything else is theirs, unchanged.

## Input and output

| | Shape and type | Meaning |
|:--|:--|:--|
| Input `input` | `[1, 80, 80, 3]` float32, **NHWC** | the 80x80 face crop in **B, G, R** order, raw pixel values **0..255** (no scaling, no mean, no channel swap). The ONNX file takes the same values in NCHW order `[1, 3, 80, 80]`. |
| Output `Identity` | `[1, 3]` float32 | logits. Apply softmax; **index 1 = live**. |

The tensor names are onnx2tf's own: input `input`, output `Identity` (the ONNX file calls its output `output`). The
files have no signature, so read the tensors by index 0. Each model expects its own crop: V2 is used with crop
scale 2.7 and V1SE with 4.0, as on the server.

## How we built them (1 December 2026)

- **Machine:** Windows 11 x86-64 laptop, Intel Core i3-10105 (AVX2, no AVX-512).
- **Python 3.11.3**, from the NuGet package `python` 3.11.3 (its SHA-512 matched nuget.org; its binaries are
  byte-identical to python.org's 3.11.3 embeddable zip, whose MD5 matched python.org). No system install: a private
  copy in a scratch folder.
- **Tools:** a fresh virtual environment installed only from `requirements.txt` with `pip --require-hashes`
  (pip 22.3.1, offline from hash-checked downloads). The versions that matter: onnx2tf 1.28.8, tensorflow 2.19.0,
  onnx 1.17.0, onnxruntime 1.18.1, onnx_graphsurgeon 0.6.1, ai-edge-litert 2.4.1, numpy 1.26.4, protobuf 3.20.3.
- **One pin changed from the developer's file:** `backports-strenum` 1.3.1 declares `Requires-Python <3.11` on PyPI
  (both its wheel and its source), so pip refuses it on 3.11. 1.2.8 (`>=3.8.6,<4.0.0`, hashes from PyPI) is the
  version pip accepts, and is what `ai-edge-litert` needs. Nothing else changed.
- **Windows path length:** TensorFlow 2.19's wheel has file paths of about 154 characters, so on Windows with long
  paths off (the default) the virtual environment must sit in a short folder. We mapped a drive letter to the build
  folder for the run (`subst`, removed afterwards) instead of changing the system setting.
- **Run:** `convert.py` unchanged in its conversion, once per model, about 30 seconds each. No network or program
  refusals were logged; onnx2tf's own ONNX-against-TensorFlow check reported a match. Two clean runs gave the same
  bytes.

## How to rebuild

Needs Python 3.11. Build **outside the repository checkout**, so that no environment or build output can be
committed by mistake. The commands below run from the checkout's root and use a folder next to it,
`../minifasnet-build` (on Windows, keep that folder's path short; see above).

1. Create a fresh virtual environment and install the exact versions. pip refuses any file whose hash is not listed:

   ```
   python3.11 -m venv ../minifasnet-build/conv
   ../minifasnet-build/conv/bin/python -m pip install --require-hashes \
       -r deployment/face-models/minifasnet-litert/requirements.txt
   ```

   (On Windows the interpreter is `conv\Scripts\python.exe`.)

2. Put the two original ONNX files in the working folder's `models/` subfolder. The repository's fetch tool
   downloads every pinned face model and refuses any file whose checksum differs; only the two MiniFASNet files are
   used:

   ```
   python3 tools/fetch_face_models.py --output ../minifasnet-build/models
   cp deployment/face-models/minifasnet-litert/convert.py ../minifasnet-build/
   ```

3. Run the conversion from the working folder, once per model:

   ```
   cd ../minifasnet-build
   conv/bin/python -I convert.py MiniFASNetV2
   conv/bin/python -I convert.py MiniFASNetV1SE
   ```

   Each run ends with the file's SHA-256 and either `SHA-256 matches the files we ship` or an error saying it
   differs. The results are `out/<model>/<model>_float32.tflite`. onnx2tf also writes a float16 file and a
   SavedModel there; they are not used.

4. Compare with this folder: `sha256sum out/*/*_float32.tflite` against `SHA256SUMS`. If they differ, see
   "Reproducibility" before doing anything else.

What `convert.py` takes care of:

- **No downloads.** onnx2tf's self-check downloads a sample image set from GitHub when a file named
  `calibration_image_sample_data_20x128x128x3_float32.npy` is missing from the current folder. That set could show
  real people, so it must not be fetched. The script first replaces `socket.connect`, `connect_ex`,
  `create_connection` and `getaddrinfo` with functions that raise, and points `HTTP_PROXY` / `HTTPS_PROXY` at a
  closed local port. It then writes a file of that name containing seeded random numbers (`numpy` `default_rng(0)`).
  The file is used only for onnx2tf's check that ONNX and TensorFlow agree; it does not change the converted model.
- **The input file is not changed.** onnx2tf rewrites the ONNX file it is given, so the script converts a copy in
  `work/`, checks the SHA-256 of that copy, and leaves `models/` untouched. It also deletes `out/<model>/` first,
  so an old result is never reported.
- **No other programs.** onnx-simplifier and tensor-name copying (which would start `flatc` and `curl`) are
  switched off, and starting a program is refused from before numpy and onnx2tf are imported:
  `subprocess.Popen` (replaced by a subclass that raises), `os.system`, `os.exec*`, `os.spawn*`,
  `os.posix_spawn*`, `os.startfile` and, on Windows, `_winapi.CreateProcess`. This guards Python-level calls only;
  native code or ctypes could still start a program. Until 6 December 2026 only `subprocess.Popen` was replaced,
  after `import onnx2tf`; the fuller block is the developer's, taken from #229. It changes nothing in the
  conversion itself, so the files we ship and their SHA-256 stay as they are.
- Everything else is the original call: `batch_size=1` and `check_onnx_tf_outputs_elementwise_close_full=True`.

## Reproducibility

The conversion is **deterministic on one machine**: our two clean runs gave identical bytes, and the developer's
repeated runs on their machine gave identical bytes too. **It is not byte-identical across machines.** Our rebuild,
with the same script and the same pins (except `backports-strenum`, which the converter does not use for the
numbers), differs from the developer's files:

- the graph, operators, the 236 (V2) and 264 (V1SE) tensors with their names, shapes, types and buffer links, the
  description and the metadata are identical;
- exactly one buffer differs per model: the `[128, 512]` float32 weight of the second-to-last `FULLY_CONNECTED`
  operation, which is the ONNX `MatMul (512→128)` with its `BatchNormalization` folded in, a value the converter
  computes on the build machine;
- 13,867 of its 65,536 values differ in V2 (by at most 3.73e-9; the largest weight is 0.024), and 8,019 in V1SE
  (by at most 1.86e-9), i.e. one or two units in the last place of a float32.

The likely cause is a different floating-point path on a different processor (not proven). So a rebuild elsewhere
may not match `SHA256SUMS`. **The checksums we ship are ours.** A rebuild that differs is acceptable only if it
gives the same answers (next section); a change of the shipped files always goes through a pull request.

## Evidence that the answers do not change

**Our files against the developer's (1 December 2026):** both versions of each model in LiteRT 2.4.1 (one thread)
on the same 500 seeded random inputs: largest difference in the raw outputs 4.77e-7, in the live score 1.19e-7.
That is far below the developer's acceptance tolerance (about 3e-6) and cannot change a decision.

**The developer's files against the original ONNX files** (the developer's evidence, from #229). Reference: OpenCV
DNN 5.0.0 running the original ONNX files, as the server and the earlier app did. Compared: LiteRT
(`ai-edge-litert` 2.4.1, one thread) running the converted files on the identical input. A decision is live (0.80 or
more), not live (below 0.30) or unsure (in between). A form is accepted only if it changes **no** decision. All
inputs are synthetic and generated from fixed seeds; no picture of a person was used.

| Test | Inputs | Decisions changed | Largest difference in the live score |
|:--|--:|--:|--:|
| Conversion check, per model: drawn face-like scenes, print-like and screen-like scenes, framed photos, random tensors, and 400 inputs within 0.002 of the 0.30 and 0.80 lines | 3,100 per model, 6,200 in all | **0** | 2.37e-6 (V2) and 2.41e-6 (V1SE) with LiteRT's default XNNPACK kernels; 2.81e-6 and 2.43e-6 with its reference kernels |
| The same, average of both models as the app decides | 2,100 scenes | **0** | 2.14e-6 |
| The app's own test tool: the exact crops the app makes from seeded pictures | 1,050 | **0** | 2.47e-6 |

For scale: ONNX Runtime and OpenCV, two good runtimes running the **same** .onnx file, differ by up to 2.7e-6 on the
same inputs. Our files differ from the developer's by less than a tenth of that.

**Why not float16 or int8** (the developer's measurements). onnx2tf also makes a float16 file, and TensorFlow's
dynamic-range int8 quantisation makes a smaller file. On the same inputs, float16 changed 100 / 107 decisions
(V2 / V1SE, of 3,100 each; largest difference 0.0071), and int8 217 to 259 (largest difference 0.066 to 0.15). Both
were rejected. float32 is the same size as the ONNX file (1.75 MB each).

On the phone, use LiteRT's default CPU path (XNNPACK, float32). Do not enable a GPU delegate, float16 or NPU
acceleration, since those are reduced-precision paths like the rejected forms.

## Security of the build tools (checked 1 December 2026)

The tools run by hand, once, offline, on the two hash-checked ONNX files above; nothing of them ships to a server or
a phone. Advisories at the pinned versions (GitHub Advisory Database and OSV.dev, all 55 pins of
`requirements.txt`): see `docs/decisions.md`, "MiniFASNet LiteRT files built by us". In short: **onnx 1.17.0** has
13 GitHub advisories (4 high) and **protobuf 3.20.3** has 2 (high), all about loading untrusted models, external
data, symlinks, the model hub or untrusted JSON. None applies to this use (trusted, pinned input; no external data;
no hub; network blocked), so the owner accepted them in writing for this offline build only (1 December 2026,
decision 18); any other use needs a new check, and every rebuild re-checks them first. A newer onnx needs an onnx2tf that supports it
and a rebuild through a pull request. No advisories for the other 53 pins.

## Our own copy of the build

`build-files.json` lists every package file the build installed (55, from PyPI) and the NuGet Python 3.11.3 package
it ran on, each with its publisher URL and SHA-256 (checked against PyPI and against the files we installed). The
upstream-copies job (`tools/upstream_copies.py`, P124) keeps a copy of each, so a rebuild never depends on PyPI or
NuGet still serving them; to rebuild from our copy, fetch the files from the copy store by their SHA-256 and install
with `pip install --no-index --find-links <folder> --require-hashes -r requirements.txt`. ONNX Runtime's GitHub
repository answered 404 on 1 December 2026 (its PyPI releases continue); that is one reason the copy matters.
