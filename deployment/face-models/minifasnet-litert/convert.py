"""Convert one MiniFASNet ONNX model to a float32 LiteRT (.tflite) file with onnx2tf.

All network access is blocked before any conversion tool is imported (onnx2tf would
otherwise download a sample image set from the internet for its self-check). Starting
another program is refused from before numpy and onnx2tf are imported: subprocess.Popen,
os.system, os.exec*, os.spawn*, os.posix_spawn* and os.startfile (those the platform has)
and _winapi.CreateProcess on Windows raise instead. This guards Python-level calls only; it is
not a sandbox: native code or ctypes could still start a program. (The fuller block is the
developer's, from #229.)

Usage, from a working folder OUTSIDE the repository checkout that holds models/<name>.onnx:
    python -I convert.py MiniFASNetV2
    python -I convert.py MiniFASNetV1SE
Result: out/<name>/<name>_float32.tflite (onnx2tf also writes a float16 file and a
SavedModel there; they are not used). The folder also gets work/ and a calibration file.
"""
import os
import socket


def _no_network(*args, **kwargs):
    raise OSError("network access is blocked during the conversion")


socket.socket.connect = _no_network
socket.socket.connect_ex = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network
for _var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
    os.environ[_var] = "http://127.0.0.1:9"  # a closed local port
for _var in ("NO_PROXY", "no_proxy"):
    os.environ.pop(_var, None)

import hashlib  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402


def _no_program(*args, **kwargs):
    raise OSError("starting another program is refused during the conversion")


class _NoProgram(subprocess.Popen):
    """Replaces subprocess.Popen. A class, because libraries subclass Popen when imported (asyncio)."""

    def __init__(self, *args, **kwargs):
        _no_program()


# onnx2tf can start other programs (onnxsim; flatc and curl for tensor renaming); none may run,
# also not while numpy, onnx2tf and their libraries are being imported.
subprocess.Popen = _NoProgram
for _name in ("system", "startfile", "posix_spawn", "posix_spawnp", "execl", "execle", "execlp", "execlpe", "execv",
              "execve", "execvp", "execvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp",
              "spawnvpe"):
    if hasattr(os, _name):  # the set differs between Windows and Linux or macOS
        setattr(os, _name, _no_program)
if sys.platform == "win32":
    import _winapi  # noqa: E402

    _winapi.CreateProcess = _no_program

# SHA-256 of the unmodified upstream ONNX files, and of the files we ship (built by us on 1 December 2026;
# a rebuild on another processor may differ in the last bits: see README.md, "Reproducibility").
ONNX_SHA256 = {
    "MiniFASNetV2": "b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
    "MiniFASNetV1SE": "ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676",
}
TFLITE_SHA256 = {
    "MiniFASNetV2": "a249a01fb3897efa914ebfe2ddd092f8a72d84bf330d5e64d881c171758c7952",
    "MiniFASNetV1SE": "b0ddde56117bf7aa4514cd601642122b31d2f1f99630ad0536d0e5ceb36e2ef3",
}
# onnx2tf loads this file from the current folder for its self-check, and downloads
# it when it is missing. A local file of seeded random numbers replaces it; it only
# feeds the ONNX-vs-TensorFlow check and does not change the converted model.
CALIBRATION = "calibration_image_sample_data_20x128x128x3_float32.npy"


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


if len(sys.argv) != 2 or sys.argv[1] not in ONNX_SHA256:
    sys.exit(f"usage: python -I convert.py {{{'|'.join(ONNX_SHA256)}}}\n"
             "run it in a working folder that holds models/<name>.onnx (see README.md)")
name = sys.argv[1]
# onnx2tf rewrites its input file in place, so it gets a copy; the copy is what is checked.
work = f"work/{name}.onnx"
os.makedirs("work", exist_ok=True)
shutil.copyfile(f"models/{name}.onnx", work)
if sha256(work) != ONNX_SHA256[name]:
    sys.exit(f"models/{name}.onnx is not the original upstream file (SHA-256 differs)")
output = f"out/{name}"
shutil.rmtree(output, ignore_errors=True)  # never report a stale result

import numpy as np  # noqa: E402

if not os.path.isfile(CALIBRATION):
    np.save(CALIBRATION, np.random.default_rng(0).random((20, 128, 128, 3), dtype=np.float32))

import onnx2tf  # noqa: E402


onnx2tf.convert(
    input_onnx_file_path=work,
    output_folder_path=output,
    batch_size=1,
    # True would rename the tensors with flatc and download a schema with curl; the
    # published files keep onnx2tf's own names (input "input", output "Identity").
    copy_onnx_input_output_names_to_tflite=False,
    non_verbose=True,
    # onnx-simplifier would run as a separate program. It does not change these models
    # (same .tflite bytes with or without it), so it is switched off.
    not_use_onnxsim=True,
    check_onnx_tf_outputs_elementwise_close_full=True,
)

result = f"{output}/{name}_float32.tflite"
digest = sha256(result)
print(f"{digest}  {result}")
if digest != TFLITE_SHA256[name]:
    sys.exit("SHA-256 differs from the files we ship. On another processor this can happen; compare the answers\n"
             "as README.md describes and never replace the shipped files without a pull request.")
print("SHA-256 matches the files we ship")
