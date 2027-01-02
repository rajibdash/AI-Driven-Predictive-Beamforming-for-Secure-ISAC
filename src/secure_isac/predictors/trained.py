#!/usr/bin/env python3
# Author: Rajib Dash
"""Forecasts of a trained network for P1, and the file of its weights."""
import numpy as np

from ..records import checksum, new_file
from .attention import AttentionNetwork
from .base import Predictor
from .features import history_features
from .network import GruNetwork, Network

NETWORKS: dict[str, type[Network]] = {"gru": GruNetwork, "attention": AttentionNetwork}

CHUNK = 1024  # samples at once, which limits the memory


def save_weights(path, network: Network, scale: float, seed: int):
    """Write the parameters, the calibration, and the training seed to a new file."""
    with new_file(path) as part, part.open("wb") as file:
        np.savez(file, calibration=np.float64(scale), seed=np.int64(seed), **network.parameters)


def method_of(path, settings):
    """Method of the network in a file, which follows from the names of its parameters.

    The names do not depend on the sizes in the settings.
    """
    with np.load(path, allow_pickle=False) as data:
        names = set(data.files) - {"calibration", "seed"}
    for method, network in NETWORKS.items():
        if names == set(network.shapes(settings)):
            return method
    raise ValueError(f"{path} holds no known network")


def load_weights(path, settings):
    """Network, calibration, and training seed. Files that contain program code are refused."""
    with np.load(path, allow_pickle=False) as data:
        parameters = {name: data[name] for name in data.files}
    for name in ("calibration", "seed"):
        if name not in parameters:
            raise ValueError(f"the file of weights has no {name}")
    scale, seed = float(parameters.pop("calibration")), int(parameters.pop("seed"))
    if not (np.isfinite(scale) and scale > 0):
        raise ValueError("the calibration must be a number above 0")
    return NETWORKS[settings.method](settings, parameters), scale, seed


class TrainedPredictor(Predictor):
    """Trained network with calibrated deviation."""

    def __init__(self, settings, radio, weights):
        super().__init__(settings, radio)
        self.network, self.scale, self.seed = load_weights(weights, settings)
        # Name, version, and training seed (docs/specs/records.md). The checksum is the version
        self.model_id = f"{settings.method}-{checksum(weights)[:12]}-seed{self.seed}"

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
