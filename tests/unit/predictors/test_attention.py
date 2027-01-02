#!/usr/bin/env python3
# Author: Rajib Dash
"""Network with convolution, attention, and LSTM: each equation, its gradients, and its use."""
from dataclasses import replace
from math import cos, exp, sin, sqrt, tanh

import numpy as np
import pytest

from secure_isac.config import Attention, ConfigError, load_predictor
from secure_isac.native.core_structures import BeamCoreError
from secure_isac.predictors import create
from secure_isac.predictors.attention import AttentionNetwork
from secure_isac.predictors.network import Adam, GruNetwork
from secure_isac.predictors.trained import load_weights, method_of, save_weights
from secure_isac.studies.forecast_study import study
from secure_isac.training import trajectory_set
from secure_isac.training.train_network import train


@pytest.fixture(scope="module")
def settings(configs):
    return load_predictor(configs / "predictor" / "attention.yaml")


@pytest.fixture(scope="module")
def small(settings):
    return replace(settings, dense_units=10, attention=Attention(4, 2, 2, 8, 6, 5),
                   training=replace(settings.training, batch_size=64, max_epochs=3,
                                    learning_rate=0.01))


def batch(settings, samples=5, steps=4, dtype=np.float64):
    rng = np.random.default_rng(3)
    network = AttentionNetwork.create(settings, rng, dtype)
    history = rng.normal(size=(samples, steps, 129)).astype(dtype)
    history[..., 128] = rng.uniform(0.01, 1.3, (samples, steps))  # age in seconds
    return (network, history, rng.uniform(0.01, 0.17, samples),
            rng.uniform(-125, -70, (samples, 64)), rng.integers(0, 64, samples))


def test_size_is_below_the_one_of_the_gru(settings):
    shapes = AttentionNetwork.shapes(settings)
    assert sum(np.prod(s) for s in shapes.values()) == sum([
        18 * 4 + 4, 65 * 64 + 64,                     # convolution and dense layer
        4 * (64 * 64 + 64), 2 * (64 * 64 + 64), 4 * 64,  # attention, dense layers, scales
        2 * 64 * 256 + 256,                           # LSTM
        65 * 128 + 128, 128 * 128 + 128]) == 87_500   # output


def test_forward_step_by_step(small):
    """One value at a time, with the equations of each layer."""
    network, history, horizon, _, _ = batch(small, samples=1, steps=3)
    p = {k: v.tolist() for k, v in network.parameters.items()}
    mean, log_variance = network.forward(history, horizon)

    def dense(x, name):
        return [sum(a * row[j] for a, row in zip(x, p[name], strict=True)) + p[f"{name}_bias"][j]
                for j in range(len(p[f"{name}_bias"]))]

    def normalize(x, name):
        m = sum(x) / len(x)
        d = sqrt(sum((v - m) ** 2 for v in x) / len(x) + 1e-5)
        return [(v - m) / d * s + b for v, s, b in zip(x, p[name], p[f"{name}_bias"],
                                                       strict=True)]

    steps = []
    for report in history[0].tolist():
        layers = [[report[64 * k + 16 * r:64 * k + 16 * (r + 1)] for r in range(4)]
                  for k in range(2)]
        value = {}
        for r in range(4):
            for c in range(16):
                near = [layers[k][i][j] if 0 <= i < 4 and 0 <= j < 16 else 0.0
                        for k in range(2) for i in (r - 1, r, r + 1) for j in (c - 1, c, c + 1)]
                value[r, c] = [v if v > 0 else 0.01 * v for v in dense(near, "picture")]
        pooled = [max(value[2 * r + i, 2 * c + j][k] for i in (0, 1) for j in (0, 1))
                  for r in range(2) for c in range(8) for k in range(2)]
        angle = [report[128] / 0.02 / 10_000 ** (2 * i / 8) for i in range(4)]
        wave = [sin(a) for a in angle] + [cos(a) for a in angle]
        steps.append([a + b for a, b in zip(dense([*pooled, report[128]], "step"), wave,
                                            strict=True)])

    found = [[] for _ in steps]
    projected = [dense(x, "query") for x in steps]
    for head in range(2):
        q, k, v = ([x[8 * part + 4 * head:8 * part + 4 * head + 4] for x in projected]
                   for part in range(3))
        for t in range(3):
            score = [exp(sum(a * b for a, b in zip(q[t], other, strict=True)) / 2)
                     for other in k]
            found[t] += [sum(s * own[i] for s, own in zip(score, v, strict=True)) / sum(score)
                         for i in range(4)]
    h, c = [0.0] * 5, [0.0] * 5
    for x, own in zip(steps, found, strict=True):
        y = normalize([a + b for a, b in zip(x, dense(own, "joined"), strict=True)], "norm1")
        inner = dense([max(v, 0) for v in dense(y, "first")], "second")
        z = normalize([a + b for a, b in zip(y, inner, strict=True)], "norm2")
        total = [a + sum(h[i] * p["state"][i][j] for i in range(5))
                 for j, a in enumerate(dense(z, "input"))]
        gate = [1 / (1 + exp(-a)) for a in total[:15]]
        c = [gate[5 + i] * c[i] + gate[i] * tanh(total[15 + i]) for i in range(5)]
        h = [gate[10 + i] * tanh(c[i]) for i in range(5)]
    out = dense([max(v, 0) for v in dense([*h, horizon[0]], "dense")], "out")
    assert mean[0] == pytest.approx([-100 + 15 * v for v in out[:64]])
    assert log_variance[0] == pytest.approx(out[64:])


def test_gradients(small):
    """Single values and a random direction of each group, against the slope of the loss."""
    network, *data = batch(small)
    _, gradients = network.gradients(*data)
    assert gradients.keys() == network.parameters.keys()
    rng = np.random.default_rng(4)
    step = 1e-6
    for name, values in network.parameters.items():
        old = values.copy()
        directions = [rng.normal(size=values.shape)]
        for _ in range(8):
            one = np.zeros_like(values)
            one[tuple(rng.integers(0, n) for n in values.shape)] = 1
            directions.append(one)
        for direction in directions:
            slope = []
            for sign in (1, -1):
                values[...] = old + sign * step * direction
                slope.append(network.gradients(*data)[0])
            values[...] = old
            assert (gradients[name] * direction).sum() == pytest.approx(
                (slope[0] - slope[1]) / (2 * step), rel=1e-3, abs=1e-8), name


def test_order_and_age_of_the_reports_matter(small):
    network, history, horizon, _, _ = batch(small)
    mean, _ = network.forward(history, horizon)
    older = history.copy()
    older[..., 128] += 0.1
    for changed in (history[:, ::-1], older):
        assert not np.allclose(network.forward(changed, horizon)[0], mean)


def test_samples_do_not_influence_each_other(small):
    network, history, horizon, _, _ = batch(small)
    mean, log_variance = network.forward(history, horizon)
    for s in range(len(history)):
        one = network.forward(history[[s]], horizon[[s]])
        assert one[0][0] == pytest.approx(mean[s]) and one[1][0] == pytest.approx(log_variance[s])


def test_network_learns_a_batch(small):
    network, history, horizon, target, best = batch(small, samples=8, dtype=np.float32)
    adam = Adam(network.parameters, 0.01)
    first = network.gradients(history, horizon, target, best)[0]
    for _ in range(600):
        last, g = network.gradients(history, horizon, target, best)
        adam.update(g)
    assert last < first - 1.5
    assert np.abs(network.forward(history, horizon)[0] - target).mean() < 3
    assert all(v.dtype == np.float32 for v in (*network.parameters.values(), *g.values()))


def test_training_and_forecast_use_the_network(small, h1, tmp_path):
    """The same program trains it, a stopped run continues, and its file is recognized."""
    def join(ids):
        return trajectory_set.TrajectorySet.join([trajectory_set.measure_trajectory(
            h1.radio, small, h1.scenario, i) for i in ids])
    sets = join(range(3)), join([100_000])
    whole = train(*sets, small, h1.statistics, seed=1)
    part = replace(small, training=replace(small.training, max_epochs=1))
    train(*sets, part, h1.statistics, seed=1, checkpoint=tmp_path / "c.npz")
    again = train(*sets, small, h1.statistics, seed=1, checkpoint=tmp_path / "c.npz")
    assert isinstance(whole.network, AttentionNetwork) and again.losses == whole.losses
    assert whole.losses[-1][0] < whole.losses[0][0]
    path = tmp_path / "attention.npz"
    save_weights(path, whole.network, whole.scale, 1)
    assert method_of(path, small) == "attention"
    result = study(sets[1], small, h1.radio, h1.statistics, 7, path)
    assert (result.method, result.seed) == ("attention", 1) and 0 < result.mean_regret <= 1
    assert create(small, h1.radio, path).model_id.startswith("attention-")


def test_files_of_different_networks_are_not_mixed(small, tmp_path):
    gru = replace(small, method="gru")
    for name, network in (("gru", GruNetwork), ("attention", AttentionNetwork)):
        save_weights(tmp_path / name, network.create(small, np.random.default_rng(0)), 1.0, 0)
        assert method_of(tmp_path / name, small) == name
    with pytest.raises(ValueError, match="fit"):
        load_weights(tmp_path / "attention", gru)
    np.savez(tmp_path / "other.npz", calibration=1.0, seed=0, a=np.ones(1))
    with pytest.raises(ValueError, match="no known network"):
        method_of(tmp_path / "other.npz", small)


def test_operation_in_cpp_is_refused(small):
    """The C++ library has the GRU only, and must not read other weights."""
    from secure_isac.native.beam_core import Gru
    with pytest.raises(BeamCoreError, match="only the GRU"):
        Gru(None, AttentionNetwork.create(small, np.random.default_rng(0)), 1.0)


@pytest.mark.parametrize("values", [(3, 4, 4, 64, 64, 64), (1, 4, 4, 64, 64, 64),
                                    (64, 4, 4, 64, 64, 64), (4, 4, 3, 64, 64, 64),
                                    (4, 4, 5, 15, 64, 64), (4, 0, 4, 64, 64, 64)])
def test_sizes_that_do_not_fit_are_refused(values):
    with pytest.raises(ConfigError):
        Attention(*values)
