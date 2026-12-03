"""Безпечно витягує метадані моделі з pkl у data/model/model_meta.json.

Використовується обмежений unpickler: дозволені лише xgboost.core.Booster
(як порожня заглушка) та builtins.bytearray. Будь-який інший клас у файлі
спричинить помилку, тож довільний код із pkl не виконується.
"""
import json
import pickle
import sys
from pathlib import Path


class _BoosterStub:
    def __setstate__(self, state):
        self.state = state


class _Restricted(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) == ("xgboost.core", "Booster"):
            return _BoosterStub
        if (module, name) == ("builtins", "bytearray"):
            return bytearray
        raise pickle.UnpicklingError(f"Заборонений клас у pkl: {module}.{name}")


def main(pkl_path: str, out_path: str) -> None:
    with open(pkl_path, "rb") as f:
        obj = _Restricted(f).load()
    meta = {k: v for k, v in obj.items() if k != "booster"}
    meta["model_file"] = Path(pkl_path).name
    meta["booster_bytes"] = len(obj["booster"].state.get("handle", b"")) if hasattr(obj["booster"], "state") else None
    meta["n_features"] = len(meta.get("features", []))
    Path(out_path).write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"OK: {out_path} ({meta['n_features']} ознак, trained_until={meta.get('trained_until')})")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    main(
        sys.argv[1] if len(sys.argv) > 1 else str(root / "data/model/xgb_until_2025-12-31.pkl"),
        sys.argv[2] if len(sys.argv) > 2 else str(root / "data/model/model_meta.json"),
    )
