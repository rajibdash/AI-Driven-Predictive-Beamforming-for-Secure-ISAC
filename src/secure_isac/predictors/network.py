#!/usr/bin/env python3
# Author: Rajib Dash
"""Trained networks: their common parts, the GRU, and its gradients (docs/specs/predictor.md).

Written in NumPy, so that training and operation need no further package, and the C++ version
has one readable reference. The equations and the number of parameters are those of a common
GRU with the reset gate after the matrix product and a bias for both products:

    r, z = sigmoid(W x + U h + b)      reset gate, update gate
    n    = tanh(W x + b + r * (U h + b))
    h    = (1 - z) * n + z * h

The gradients run backwards through all steps (backpropagation through time).
"""
import numpy as np

from ..records.base import BEAMS

INPUTS = 2 * BEAMS + 1   # values, mask, and time
START_STD_DB = 8.0       # stated deviation before training, inside the limits


def sigmoid(x):
    # The limit keeps exp from overflowing. The result is then below 1e-34
    return 1 / (1 + np.exp(np.minimum(-x, 80)))


class Network:
    """Parameters, output layers, and loss that all networks share.

    A network turns the history into a state. Two dense layers, one with ReLU, turn this state
    and the horizon into the mean and the log variance of 64 beams.
    """

    def __init__(self, settings, parameters):
        self.settings = settings
        self.parameters = parameters
        shapes = self.shapes(settings)
        found = {k: v.shape for k, v in parameters.items()}
        if found != shapes:
            raise ValueError(f"the parameters {found} do not fit to the network {shapes}")
        if not all(np.isfinite(v).all() for v in parameters.values()):
            raise ValueError("a parameter is not a finite number")

    @classmethod
    def shapes(cls, settings):
        """Name and shape of each parameter."""
        raise NotImplementedError

    @classmethod
    def create(cls, settings, rng, dtype=np.float32):
        """Network with a random start."""
        raise NotImplementedError

    def forward(self, history, horizon_s, keep=False):
        """Mean in dBm and log variance, both samples x 64.

        history has the shape samples x steps x 129. With keep, the values that the gradients
        need are returned as well.
        """
        raise NotImplementedError

    def gradients(self, history, horizon_s, target_dbm, best_beam):
        """Mean loss of a batch, and its derivative by each parameter."""
        raise NotImplementedError

    @staticmethod
    def output_shapes(settings, state_units):
        """Shapes of the two dense layers after a state and the horizon."""
        d = settings.dense_units
        return {"dense": (state_units + 1, d), "dense_bias": (d,),
                "out": (d, 2 * BEAMS), "out_bias": (2 * BEAMS,)}

    @staticmethod
    def random_parameters(shapes, inputs, rng, dtype):
        """Each matrix and its bias are uniform within 1 / sqrt(number of its inputs or units)."""
        parameters = {}
        for name, shape in shapes.items():
            bound = 1 / np.sqrt(inputs[name.removesuffix("_bias")])
            parameters[name] = rng.uniform(-bound, bound, shape).astype(dtype)
        parameters["out_bias"][BEAMS:] = 2 * np.log(START_STD_DB)
        return parameters

    def output(self, state, horizon_s):
        """Mean, log variance, and the values for output_gradients."""
        p, s = self.parameters, self.settings
        joined = np.concatenate([state, horizon_s[:, None]], axis=1, dtype=state.dtype,
                                casting="same_kind")
        dense = np.maximum(joined @ p["dense"] + p["dense_bias"], 0)
        out = dense @ p["out"] + p["out_bias"]
        mean = s.rsrp_offset_dbm + s.rsrp_scale_db * out[:, :BEAMS]
        return mean, out[:, BEAMS:], (joined, dense)

    def output_gradients(self, kept, d_mean, d_log):
        """Gradients of the two dense layers, and the derivative by the state."""
        p, (joined, dense) = self.parameters, kept
        d_out = np.concatenate([d_mean * self.settings.rsrp_scale_db, d_log], axis=1
                               ).astype(dense.dtype) / len(dense)
        d_dense = (d_out @ p["out"].T) * (dense > 0)
        g = {"out": dense.T @ d_out, "out_bias": d_out.sum(axis=0),
             "dense": joined.T @ d_dense, "dense_bias": d_dense.sum(axis=0)}
        return g, (d_dense @ p["dense"].T)[:, :-1]  # without the horizon

    def std(self, log_variance, scale=1.0):
        """Deviation within the limits of the specification, after the calibration."""
        s = self.settings
        return np.clip(np.exp(np.clip(log_variance, -30, 30) / 2) * scale,
                       s.min_std_db, s.max_std_db)

    def loss(self, mean, log_variance, target_dbm, best_beam):
        """Loss of each sample, and its derivatives by the mean and by the log variance."""
        rows = np.arange(len(mean))
        std = self.std(log_variance)
        error = (mean - target_dbm) / std
        likelihood = (error**2 / 2 + np.log(std)).mean(axis=1)
        above = mean - mean.max(axis=1, keepdims=True)   # so that exp cannot overflow
        share = np.exp(above)
        total = share.sum(axis=1)
        weight = self.settings.ranking_weight
        value = likelihood - weight * (above[rows, best_beam] - np.log(total))

        d_mean = error / std / BEAMS + weight * share / total[:, None]
        d_mean[rows, best_beam] -= weight
        d_log = (1 - error**2) / 2 / BEAMS
        # At a limit, only a change back into the allowed range has an effect
        s = self.settings
        d_log[(std <= s.min_std_db) & (d_log > 0)] = 0
        d_log[(std >= s.max_std_db) & (d_log < 0)] = 0
        return value, d_mean, d_log


class GruNetwork(Network):
    """One GRU layer before the two dense layers."""

    @classmethod
    def shapes(cls, settings):
        """See Network.shapes."""
        h = settings.gru_units
        return {"input": (INPUTS, 3 * h), "input_bias": (3 * h,),
                "state": (h, 3 * h), "state_bias": (3 * h,), **cls.output_shapes(settings, h)}

    @classmethod
    def create(cls, settings, rng, dtype=np.float32):
        """See Network.create."""
        h = settings.gru_units
        inputs = {"input": h, "state": h, "dense": h + 1, "out": settings.dense_units}
        return cls(settings, cls.random_parameters(cls.shapes(settings), inputs, rng, dtype))

    def forward(self, history, horizon_s, keep=False):
        """See Network.forward."""
        p, units = self.parameters, self.settings.gru_units
        samples, steps, _ = history.shape
        # All steps at once: the input does not depend on the state
        from_input = (history.reshape(-1, INPUTS) @ p["input"] + p["input_bias"]
                      ).reshape(samples, steps, -1)
        h = np.zeros((samples, units), from_input.dtype)
        kept = []
        for t in range(steps):
            from_state = h @ p["state"] + p["state_bias"]
            gates = sigmoid(from_input[:, t, :2 * units] + from_state[:, :2 * units])
            r, z = gates[:, :units], gates[:, units:]
            own = from_state[:, 2 * units:]
            n = np.tanh(from_input[:, t, 2 * units:] + r * own)
            if keep:
                kept.append((h, r, z, own, n))
            h = (1 - z) * n + z * h
        mean, log_variance, last = self.output(h, horizon_s)
        if keep:
            return mean, log_variance, (kept, last)
        return mean, log_variance

    def gradients(self, history, horizon_s, target_dbm, best_beam):
        """See Network.gradients."""
        p, units, samples = self.parameters, self.settings.gru_units, len(history)
        mean, log_variance, (kept, last) = self.forward(history, horizon_s, True)
        value, d_mean, d_log = self.loss(mean, log_variance, target_dbm, best_beam)
        g, d_h = self.output_gradients(last, d_mean, d_log)
        dtype = d_h.dtype
        d_input = np.empty((samples, len(kept), 3 * units), dtype)
        d_state = np.empty((len(kept), samples, 3 * units), dtype)
        for t in range(len(kept) - 1, -1, -1):
            h, r, z, own, n = kept[t]                    # h is the state before the step
            d_n = d_h * (1 - z) * (1 - n**2)
            d_r = d_n * own * r * (1 - r)
            d_z = d_h * (h - n) * z * (1 - z)
            d_input[:, t] = np.concatenate([d_r, d_z, d_n], axis=1)
            d_state[t] = np.concatenate([d_r, d_z, d_n * r], axis=1)
            d_h = d_h * z + d_state[t] @ p["state"].T
        # One large product is faster than one for each step
        d_state = d_state.reshape(-1, 3 * units)
        g["state"] = np.concatenate([k[0] for k in kept]).T @ d_state
        g["state_bias"] = d_state.sum(axis=0)
        flat = d_input.reshape(-1, 3 * units)
        g["input"] = history.reshape(-1, INPUTS).T @ flat
        g["input_bias"] = flat.sum(axis=0)
        return float(value.mean()), g


class Adam:
    """Adam optimizer with its usual constants (Kingma and Ba, 2015)."""

    BETA_1, BETA_2, SMALL = 0.9, 0.999, 1e-8

    def __init__(self, parameters, learning_rate):
        self.parameters, self.rate, self.step = parameters, learning_rate, 0
        self.first = {k: np.zeros_like(v) for k, v in parameters.items()}
        self.second = {k: np.zeros_like(v) for k, v in parameters.items()}

    def update(self, gradients):
        """Change the parameters in place."""
        self.step += 1
        rate = self.rate * np.sqrt(1 - self.BETA_2**self.step) / (1 - self.BETA_1**self.step)
        small = self.SMALL * np.sqrt(1 - self.BETA_2**self.step)
        for name, g in gradients.items():
            m, v = self.first[name], self.second[name]
            m += (1 - self.BETA_1) * (g - m)
            v += (1 - self.BETA_2) * (g * g - v)
            self.parameters[name] -= (rate * m / (np.sqrt(v) + small)).astype(m.dtype)
