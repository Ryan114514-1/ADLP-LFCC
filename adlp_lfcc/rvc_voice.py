"""Local RVC v2 (48k, f0) inference for the user-supplied baiz voice."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VOICE_ROOT = PROJECT_ROOT / "models" / "voice"
BAIZ_PTH = VOICE_ROOT / "baiz.pth"
BAIZ_INDEX = VOICE_ROOT / "baiz.index"
CONTENTVEC_DIR = VOICE_ROOT / "contentvec"
RMVPE_DIR = VOICE_ROOT / "rmvpe"


class RVCVoiceError(RuntimeError):
    pass


class BaizVoice:
    """Load baiz.pth + its FAISS index and convert an input WAV to the baiz timbre.

    RVC is voice conversion, not TTS: callers first synthesize a source WAV with SAPI,
    then call convert_wav() on it.  The model is loaded on first use and kept warm.
    """

    def __init__(self, model_path: str | Path = BAIZ_PTH, index_path: str | Path = BAIZ_INDEX,
                 contentvec_dir: str | Path = CONTENTVEC_DIR, rmvpe_dir: str | Path = RMVPE_DIR,
                 device: str | None = None):
        import torch
        self._torch = torch
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        model_path = Path(model_path); index_path = Path(index_path)
        for p in (model_path, contentvec_dir, rmvpe_dir):
            if not Path(p).exists():
                raise RVCVoiceError("缺少 baiz 音色资源：" + str(p))
        sd = torch.load(str(model_path), map_location="cpu", weights_only=False)
        cfg = list(sd.get("config") or [])
        if not cfg:
            raise RVCVoiceError("baiz.pth 没有 RVC config。")
        self.sr = int(sd.get("sr", cfg[17] if len(cfg) > 17 else 48000))
        from .rvc.synthesizer import SynthesizerTrnMs768NSFsid
        self.net = SynthesizerTrnMs768NSFsid(*cfg)
        loaded = self.net.load_state_dict(sd["weight"], strict=False)
        leftovers = [k for k in loaded.missing_keys if not k.startswith("enc_q.")]
        if leftovers or loaded.unexpected_keys:
            raise RVCVoiceError("baiz.pth 权重与 RVC v2 结构不匹配：" + str((leftovers[:3], loaded.unexpected_keys[:3])))
        self.net.eval().to(self.device)
        from transformers import HubertModel
        self.hubert = HubertModel.from_pretrained(str(contentvec_dir), local_files_only=True)
        self.hubert.eval().to(self.device)
        from safetensors.torch import load_file
        from .rvc.rmvpe import RMVPE
        rm_cfg = json.loads((Path(rmvpe_dir) / "config.json").read_text(encoding="utf-8"))
        self.rmvpe = RMVPE(**rm_cfg)
        rm_state = load_file(str(Path(rmvpe_dir) / "model.safetensors"))
        self.rmvpe.load_state_dict(rm_state, strict=True)
        self.rmvpe.eval().to(self.device)
        self.index = None; self.index_vectors = None
        if index_path.exists():
            import faiss
            # faiss FileIOReader cannot open paths containing Chinese (our project path).
            # Deserialize the index from bytes instead.
            with open(index_path, "rb") as fh:
                self.index = faiss.deserialize_index(np.frombuffer(fh.read(), dtype=np.uint8))
            self.index.nprobe = 4
            self.index_vectors = self.index.reconstruct_n(0, self.index.ntotal)
        self._lock = __import__("threading").Lock()

    @staticmethod
    def _coarse_pitch(torch: Any, pitchf: Any) -> Any:
        f0_mel = 1127 * torch.log(1 + pitchf / 700)
        f0_mel = (f0_mel - 1127 * np.log(1 + 50.0 / 700)) * 254 / (
            1127 * np.log(1 + 1100.0 / 700) - 1127 * np.log(1 + 50.0 / 700)) + 1
        f0_mel[f0_mel <= 1] = 1
        f0_mel[f0_mel > 255] = 255
        return torch.clamp(torch.round(f0_mel).long(), 1, 255)

    def convert_wav(self, input_wav: str | Path, output_wav: str | Path,
                    index_rate: float = 0.75, pitch_shift: float = 0.0) -> float:
        """Convert a source WAV to the baiz timbre. Returns output duration in seconds."""
        import librosa
        import soundfile as sf
        torch = self._torch
        with self._lock, torch.inference_mode():
            w16, _ = librosa.load(str(input_wav), sr=16000, mono=True)
            if not len(w16):
                raise RVCVoiceError("SAPI 生成的是空音频。")
            w16 = np.asarray(w16, dtype=np.float32)
            w = np.pad(w16, (16000, 16000), mode="reflect")
            x = torch.from_numpy(w).float().unsqueeze(0).to(self.device)
            hidden = self.hubert(x, output_hidden_states=True).hidden_states[12]
            feat = hidden[0].float()             # [T, 768]
            feat0 = feat.unsqueeze(0).clone()    # protect (unvoiced) uses the unindexed original
            if self.index is not None and index_rate > 0:
                npy = feat.detach().cpu().numpy().astype("float32")
                score, ix = self.index.search(npy, 8)
                weight = np.square(1 / np.maximum(score, 1e-6))
                weight /= weight.sum(axis=1, keepdims=True)
                blended = np.sum(self.index_vectors[ix] * weight[:, :, None], axis=1)
                feat = (torch.from_numpy(blended).unsqueeze(0).to(self.device) * index_rate
                        + (1.0 - index_rate) * feat.unsqueeze(0))
            pf = self.rmvpe.infer(x.squeeze(0), thred=0.03, return_tensor=True)
            if pitch_shift:
                pf = pf * (2.0 ** (pitch_shift / 12.0))
            pitch = self._coarse_pitch(torch, pf)
            # official RVC v2 doubles feature length (16k HuBERT → 48k generator timing)
            feat = torch.nn.functional.interpolate(feat.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
            feat0 = torch.nn.functional.interpolate(feat0.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
            plen = feat.shape[1]
            pitch = pitch.unsqueeze(0)[:, :plen]
            pitchf = pf.unsqueeze(0)[:, :plen]
            pitchff = pitchf.clone(); pitchff[pitchf > 0] = 1.0; pitchff[pitchf < 1] = 0.33
            pitchff = pitchff.unsqueeze(-1)
            feat = (feat * pitchff + feat0 * (1.0 - pitchff)).to(feat0.dtype)
            pl = torch.tensor([plen], device=self.device, dtype=torch.int32)
            sid = torch.tensor([0], device=self.device, dtype=torch.int32)
            out, _, _ = self.net.infer(feat, pl, pitch, pitchf, sid)
            audio = out.squeeze().float().cpu().numpy()
            audio = audio[self.sr : -self.sr] if len(audio) > 2 * self.sr else audio
            if not len(audio) or float(np.max(np.abs(audio))) < 1e-5:
                raise RVCVoiceError("RVC 输出是静音。")
            # gentle peak guard only; do not alter timbre with EQ/normalisation chains
            peak = float(np.max(np.abs(audio)))
            if peak > 0.98:
                audio = audio * (0.98 / peak)
            sf.write(str(output_wav), audio, self.sr)
            return float(len(audio) / self.sr)
