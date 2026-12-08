import json
import os
import sys

REPO_ROOT = r"C:\Users\naida\OneDrive\Desktop\Dwani"
PHASE510_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase510")
PHASE513A_DIR = os.path.join(REPO_ROOT, "tests", "experiments", "phase513a")
MANUAL_DIR = os.path.join(PHASE513A_DIR, "manual_examples")

sys.path.insert(0, PHASE510_DIR)
sys.path.insert(0, PHASE513A_DIR)
from evaluate_tenglish import score_utterance  # noqa: E402
from run_phase513a import parse_audio_norm_logs, run_job, sha256_file, wav_rms_peak_db, VAD_EXE  # noqa: E402


def main() -> None:
    manifest_path = os.path.join(MANUAL_DIR, "manifest_template.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    ready = [e for e in manifest["examples"] if e.get("wav_path") and e.get("verified_transcript")]
    if not ready:
        print("No recorded & verified entries found in manifest_template.json. Nothing fabricated or run.")
        return

    results = []
    for item in ready:
        wav_path = item["wav_path"]
        sha_before = sha256_file(wav_path)
        levels = wav_rms_peak_db(wav_path)
        entry_for_score = {"id": item["id"], "test_category": item["volume_condition"], "reference_transcript": item["verified_transcript"], "english_tokens": []}

        per_mode = {}
        for flag in ("0", "1"):
            run = run_job([VAD_EXE, "silero", wav_path], {"DWANI_AUDIO_NORMALIZATION": flag})
            vad_json = json.loads(run["stdout"])
            norm_logs = parse_audio_norm_logs(run["stderr"])
            sc = score_utterance(entry_for_score, vad_json["final_tenglish"])
            per_mode[f"norm_{flag}"] = {
                "applied_gain_db": max((l["gain_db"] for l in norm_logs), default=0.0),
                "norm_logs": norm_logs,
                "raw_asr_output": vad_json["raw_telugu"],
                "transliteration_output": vad_json["roman_transliteration"],
                "vocabulary_changes": [s.get("vocabulary_changes", []) for s in vad_json.get("segments", [])],
                "final_output": vad_json["final_tenglish"],
                "wer_pct": sc["wer_pct"],
                "cer_pct": sc["cer_pct"],
                "wall_ms": run["wall_ms"],
                "cpu_ms": run["cpu_ms"],
                "peak_ram_mb": run["peak_ram_mb"],
            }

        sha_after = sha256_file(wav_path)
        results.append({
            "id": item["id"],
            "volume_condition": item["volume_condition"],
            "wav_path": wav_path,
            "original_unchanged": sha_before == sha_after,
            "input_rms_dbfs": levels["rms_dbfs"],
            "input_peak_dbfs": levels["peak_dbfs"],
            "verified_transcript": item["verified_transcript"],
            **per_mode,
        })

    out_path = os.path.join(MANUAL_DIR, "manual_examples_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"count": len(results), "results": results}, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(results)} evaluated manual examples to {out_path}")


if __name__ == "__main__":
    main()
