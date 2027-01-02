#!/usr/bin/env python3
# Author: Rajib Dash
"""Network with convolution, attention, and LSTM, as a second opponent for the GRU (M1.13).

The layers follow the network of the article in docs/papers, which outputs antenna weights.
Here the output is the forecast of 64 beams, so input, loss, and training are those of the GRU:

    each report:  picture of the beams -> 3 x 3 convolution -> leaky ReLU -> 2 x 2 maximum
                  -> dense, plus sine and cosine of the age of the report
    all reports:  attention, add and normalize, two dense layers, add and normalize -> LSTM
    output:       last state and horizon -> two dense layers, as in the GRU

All reports are from the past, so the attention needs no mask against future ones. As in the
GRU, a beam that is missing in a report has the value 0 and the mask 0.
"""
import numpy as np

from ..records.base import BEAMS
from .network import Network, sigmoid

LEAK = 0.01            # slope of the leaky ReLU below 0
AGE_UNIT_S = 0.02      # the age counts in decision intervals
LONGEST_WAVE = 10_000  # of the sine and cosine, as in Vaswani et al. (2017)
SMALL = 1e-5           # keeps the normalization from dividing by zero
SCALES = ("norm1", "norm2")


def position(age_s, width, dtype):
    """Sine and cosine of the age, with a different wavelength in each pair of values."""
    rate = LONGEST_WAVE ** (-np.arange(0, width, 2) / width) / AGE_UNIT_S
    phase = age_s[..., None] * rate
    return np.concatenate([np.sin(phase), np.cos(phase)], axis=-1).astype(dtype)


def _softmax(x):
    share = np.exp(x - x.max(axis=-1, keepdims=True))
    return share / share.sum(axis=-1, keepdims=True)


def _normalize(x, scale, shift):
    centred = x - x.mean(axis=-1, keepdims=True)
    inverse = 1 / np.sqrt((centred**2).mean(axis=-1, keepdims=True) + SMALL)
    unit = centred * inverse
    return unit * scale + shift, (unit, inverse)


def _normalize_back(d, kept, scale):
    """Derivatives by the input, the scale, and the shift."""
    unit, inverse = kept
    own = d * scale
    d_x = inverse * (own - own.mean(axis=-1, keepdims=True)
                     - unit * (own * unit).mean(axis=-1, keepdims=True))
    return d_x, _sum(d * unit), _sum(d)


def _sum(d):
    return d.reshape(-1, d.shape[-1]).sum(axis=0)


def _product(x, d):
    """Gradient of a matrix: sum over all samples and steps."""
    return x.reshape(-1, x.shape[-1]).T @ d.reshape(-1, d.shape[-1])


class AttentionNetwork(Network):
    """See the top of this file."""

    @classmethod
    def shapes(cls, settings):
        """See Network.shapes."""
        a = settings.attention
        w, units = a.width, a.lstm_units
        pooled = BEAMS // 4 * a.channels
        layers = {"picture": (18, a.channels), "step": (pooled + 1, w),
                  "query": (w, 3 * w), "joined": (w, w),
                  "first": (w, a.forward_units), "second": (a.forward_units, w),
                  "input": (w, 4 * units), "state": (units, 4 * units)}
        shapes: dict[str, tuple[int, ...]] = {}
        for name, shape in layers.items():
            shapes[name] = shape
            if name != "state":  # the LSTM has one bias for both of its products
                shapes[f"{name}_bias"] = shape[1:]
        for name in SCALES:
            shapes[name] = shapes[f"{name}_bias"] = (w,)
        return {**shapes, **cls.output_shapes(settings, units)}

    @classmethod
    def create(cls, settings, rng, dtype=np.float32):
        """See Network.create."""
        shapes = cls.shapes(settings)
        inputs = {name: shape[0] for name, shape in shapes.items()}
        parameters = cls.random_parameters(shapes, inputs, rng, dtype)
        for name in SCALES:
            parameters[name][...] = 1
            parameters[f"{name}_bias"][...] = 0
        units = settings.attention.lstm_units
        parameters["input_bias"][units:2 * units] = 1  # the LSTM starts by remembering
        return cls(settings, parameters)

    def _pictures(self, history):
        """The 3 x 3 neighbours of each beam, with values and mask. Zeros surround the beams."""
        rows = self.settings.attention.beam_rows
        columns = BEAMS // rows
        picture = history[..., :2 * BEAMS].reshape(-1, 2, rows, columns)
        padded = np.pad(picture, ((0, 0), (0, 0), (1, 1), (1, 1)))
        near = np.lib.stride_tricks.sliding_window_view(padded, (3, 3), axis=(2, 3))
        return near.transpose(0, 2, 3, 1, 4, 5).reshape(-1, rows, columns, 18)

    def _steps(self, history):
        """One vector for each report."""
        p, a = self.parameters, self.settings.attention
        samples, steps, _ = history.shape
        near = self._pictures(history)
        value = near @ p["picture"] + p["picture_bias"]
        value = np.where(value > 0, value, LEAK * value)
        count, rows, columns, channels = value.shape
        # The four neighbours of each maximum become the last dimension
        groups = value.reshape(count, rows // 2, 2, columns // 2, 2, channels)
        groups = groups.transpose(0, 1, 3, 5, 2, 4).reshape(count, -1, 4)
        strongest = groups.argmax(axis=2)[..., None]
        pooled = np.take_along_axis(groups, strongest, axis=2)[..., 0]
        age = history[..., -1]
        features = np.concatenate([pooled.reshape(samples, steps, -1), age[..., None]], axis=2)
        x = features @ p["step"] + p["step_bias"] + position(age, a.width, features.dtype)
        return x, (near, strongest, features)

    def _steps_back(self, d, kept, g):
        p = self.parameters
        near, strongest, features = kept
        g["step"], g["step_bias"] = _product(features, d), _sum(d)
        count, rows, columns, _ = near.shape
        d_pooled = (d @ p["step"].T)[..., :-1].reshape(count, -1, 1)
        groups = np.zeros((count, d_pooled.shape[1], 4), d.dtype)
        np.put_along_axis(groups, strongest, d_pooled, axis=2)
        d_value = groups.reshape(count, rows // 2, columns // 2, -1, 2, 2)
        d_value = d_value.transpose(0, 1, 4, 2, 5, 3).reshape(count, rows, columns, -1)
        positive = near @ p["picture"] + p["picture_bias"] > 0
        d_value = np.where(positive, d_value, LEAK * d_value)
        g["picture"], g["picture_bias"] = _product(near, d_value), _sum(d_value)

    def _encode(self, x):
        """Attention between all reports of a sample, and two dense layers for each of them."""
        p, heads = self.parameters, self.settings.attention.heads
        samples, steps, width = x.shape
        size = width // heads

        def split(values):
            return values.reshape(samples, steps, heads, size).transpose(0, 2, 1, 3)

        query, key, value = map(split, np.split(x @ p["query"] + p["query_bias"], 3, axis=2))
        share = _softmax(query @ key.transpose(0, 1, 3, 2) / size**0.5)
        found = (share @ value).transpose(0, 2, 1, 3).reshape(samples, steps, width)
        y, norm1 = _normalize(x + found @ p["joined"] + p["joined_bias"], p["norm1"],
                              p["norm1_bias"])
        first = np.maximum(y @ p["first"] + p["first_bias"], 0)
        z, norm2 = _normalize(y + first @ p["second"] + p["second_bias"], p["norm2"],
                              p["norm2_bias"])
        return z, (x, query, key, value, share, found, norm1, y, first, norm2)

    def _encode_back(self, d, kept, g):
        p, heads = self.parameters, self.settings.attention.heads
        x, query, key, value, share, found, norm1, y, first, norm2 = kept
        samples, steps, width = x.shape
        size = width // heads
        d, g["norm2"], g["norm2_bias"] = _normalize_back(d, norm2, p["norm2"])
        g["second"], g["second_bias"] = _product(first, d), _sum(d)
        d_first = (d @ p["second"].T) * (first > 0)
        g["first"], g["first_bias"] = _product(y, d_first), _sum(d_first)
        d, g["norm1"], g["norm1_bias"] = _normalize_back(d + d_first @ p["first"].T, norm1,
                                                         p["norm1"])
        g["joined"], g["joined_bias"] = _product(found, d), _sum(d)
        d_found = (d @ p["joined"].T).reshape(samples, steps, heads, size).transpose(0, 2, 1, 3)
        d_share = d_found @ value.transpose(0, 1, 3, 2)
        d_score = share * (d_share - (d_share * share).sum(axis=-1, keepdims=True)) / size**0.5
        parts = (d_score @ key, d_score.transpose(0, 1, 3, 2) @ query,
                 share.transpose(0, 1, 3, 2) @ d_found)
        d_query = np.concatenate([v.transpose(0, 2, 1, 3).reshape(samples, steps, width)
                                  for v in parts], axis=2)
        g["query"], g["query_bias"] = _product(x, d_query), _sum(d_query)
        return d + d_query @ p["query"].T

    def _remember(self, x):
        """LSTM over the reports, from the oldest to the newest. Returns its last state."""
        p, units = self.parameters, self.settings.attention.lstm_units
        from_input = x @ p["input"] + p["input_bias"]
        h = c = np.zeros((len(x), units), x.dtype)
        kept = []
        for t in range(x.shape[1]):
            total = from_input[:, t] + h @ p["state"]
            gates = sigmoid(total[:, :3 * units])
            write, hold, show = (gates[:, i * units:(i + 1) * units] for i in range(3))
            new = np.tanh(total[:, 3 * units:])
            before, c = c, hold * c + write * new
            shown = np.tanh(c)
            kept.append((h, before, write, hold, show, new, shown))
            h = show * shown
        return h, (x, kept)

    def _remember_back(self, d_h, kept, g):
        p = self.parameters
        x, steps = kept
        d_total = np.empty((len(x), len(steps), p["state"].shape[1]), x.dtype)
        d_c = np.zeros_like(d_h)
        for t in range(len(steps) - 1, -1, -1):
            _, before, write, hold, show, new, shown = steps[t]
            d_c = d_c + d_h * show * (1 - shown**2)
            d_total[:, t] = np.concatenate([
                d_c * new * write * (1 - write), d_c * before * hold * (1 - hold),
                d_h * shown * show * (1 - show), d_c * write * (1 - new**2)], axis=1)
            d_h, d_c = d_total[:, t] @ p["state"].T, d_c * hold
        g["input"], g["input_bias"] = _product(x, d_total), _sum(d_total)
        g["state"] = _product(np.stack([s[0] for s in steps], axis=1), d_total)
        return d_total @ p["input"].T

    def forward(self, history, horizon_s, keep=False):
        """See Network.forward."""
        x, steps = self._steps(history)
        y, encoder = self._encode(x)
        h, memory = self._remember(y)
        mean, log_variance, last = self.output(h, horizon_s)
        if keep:
            return mean, log_variance, (steps, encoder, memory, last)
        return mean, log_variance

    def gradients(self, history, horizon_s, target_dbm, best_beam):
        """See Network.gradients."""
        mean, log_variance, (steps, encoder, memory, last) = self.forward(history, horizon_s,
                                                                          True)
        value, d_mean, d_log = self.loss(mean, log_variance, target_dbm, best_beam)
        g, d = self.output_gradients(last, d_mean, d_log)
        d = self._remember_back(d, memory, g)
        d = self._encode_back(d, encoder, g)
        self._steps_back(d, steps, g)
        return float(value.mean()), g
