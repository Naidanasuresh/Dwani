import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REALTIME_DIR = os.path.join(SCRIPT_DIR, "realtime")
RESULTS_PATH = os.path.join(SCRIPT_DIR, "sarvam_results.json")
API_URL = "https://api.sarvam.ai/speech-to-text"

TARGET_RECORDINGS = [
    "utterance_20261202_125413_01.wav",
    "utterance_20261202_125433_02.wav",
    "utterance_20261202_125534_03.wav",
]


def build_multipart_body(fields: dict[str, str], file_field: str, filename: str, file_bytes: bytes) -> tuple[bytes, str]:
    boundary = f"----DwaniBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []

    for name, value in fields.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )

    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def load_existing_results() -> dict:
    if os.path.exists(RESULTS_PATH):
        with open(RESULTS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "model": "saaras:v4",
        "language_code": "te-IN",
        "mode": "translit",
        "recordings": {},
    }


def save_results(data: dict) -> None:
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main() -> None:
    api_key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not api_key:
        print("ERROR: SARVAM_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    results = load_existing_results()
    recordings_map: dict = results.setdefault("recordings", {})

    fields = {
        "model": "saaras:v4",
        "language_code": "te-IN",
        "mode": "translit",
    }

    for fname in TARGET_RECORDINGS:
        prev = recordings_map.get(fname)
        if isinstance(prev, dict) and prev.get("status") == "ok":
            print(f"[SKIP] {fname}: already processed (request_id={prev.get('request_id')}).")
            continue

        wav_path = os.path.join(REALTIME_DIR, fname)
        if not os.path.isfile(wav_path):
            recordings_map[fname] = {"status": "error", "error": f"File not found: {wav_path}"}
            save_results(results)
            print(f"[ERROR] {fname}: file not found. Stopping.", file=sys.stderr)
            sys.exit(1)

        with open(wav_path, "rb") as f:
            wav_bytes = f.read()

        body, content_type = build_multipart_body(fields, "file", fname, wav_bytes)
        req = urllib.request.Request(
            API_URL,
            data=body,
            method="POST",
            headers={
                "api-subscription-key": api_key,
                "Content-Type": content_type,
            },
        )

        print(f"[POST] {fname} ({len(wav_bytes)} bytes) -> saaras:v4 (te-IN, translit)...")
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
                http_status = resp.status
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
            recordings_map[fname] = {
                "status": "error",
                "http_status": e.code,
                "error": err_body,
            }
            save_results(results)
            print(f"[ERROR] {fname}: HTTP {e.code} - {err_body}. Stopping without retry.", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            recordings_map[fname] = {
                "status": "error",
                "error": str(e),
            }
            save_results(results)
            print(f"[ERROR] {fname}: {e}. Stopping without retry.", file=sys.stderr)
            sys.exit(1)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError:
            parsed = {"raw_text": raw_body}

        recordings_map[fname] = {
            "status": "ok",
            "http_status": http_status,
            "latency_ms": latency_ms,
            "request_id": parsed.get("request_id") if isinstance(parsed, dict) else None,
            "transcript": parsed.get("transcript") if isinstance(parsed, dict) else None,
            "raw_response": parsed,
        }
        save_results(results)
        print(f"[OK] {fname}: {latency_ms} ms | request_id={recordings_map[fname]['request_id']} | transcript={recordings_map[fname]['transcript']}")

    print(f"\nDone. Results saved to: {RESULTS_PATH}")


if __name__ == "__main__":
    main()
