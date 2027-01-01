# Author: Rajib Dash
"""GRU predictor for P1 (docs/specs/predictor.md, Model)."""
from pathlib import Path

import numpy as np

from .base import Predictor
from .features import history_features
from .network import Network

CHUNK = 1024  # samples at once, which limits the memory


def save_weights(path, network: Network, scale: float):
    """Write the parameters and the calibration to a new file."""
    with Path(path).open("xb") as file:
        np.savez(file, calibration=np.float64(scale), **network.parameters)


def load_weights(path, settings):
    """Network and calibration. Files that contain program code are refused."""
    with np.load(path, allow_pickle=False) as data:
        parameters = {name: data[name] for name in data.files}
    scale = float(parameters.pop("calibration"))
    if not (np.isfinite(scale) and scale > 0):
        raise ValueError("the calibration must be a number above 0")
    return Network(settings, parameters), scale


class GruPredictor(Predictor):
    """Trained network with calibrated deviation."""

    def __init__(self, settings, radio, network: Network, scale: float):
        super().__init__(settings, radio)
        self.network, self.scale = network, scale

    def predict(self, rsrp_dbm, mask, horizon_s):
        """See Predictor.predict."""
        back = np.arange(mask.shape[1])[::-1] * self.step_s
        parts = []
        for i in range(0, len(mask), CHUNK):
            own = slice(i, i + CHUNK)
            horizon = horizon_s[own]
            history = history_features(self.settings, rsrp_dbm[own], mask[own],
                                       horizon[:, None] + back)
            mean, log_variance = self.network.forward(history, horizon)
            parts.append((mean, self.network.std(log_variance, self.scale)))
        return tuple(np.concatenate(p) for p in zip(*parts, strict=True))
