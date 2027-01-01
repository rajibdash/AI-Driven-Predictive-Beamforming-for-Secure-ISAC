# Author: Rajib Dash
"""GRU, its gradients, and its training (docs/specs/predictor.md, Model to Training)."""
import hashlib
from dataclasses import replace
from math import exp, log

import numpy as np
import pytest
import yaml

from secure_isac import training, training_data
from secure_isac.config import load_experiment, load_predictor
from secure_isac.forecast_study import study
from secure_isac.predictors import create, history_features
from secure_isac.predictors.gru import load_weights, save_weights
from secure_isac.predictors.network import Adam, Network
from secure_isac.training import calibrate, train, validation_loss


@pytest.fixture(scope="module")
def settings(configs):
    return load_predictor(configs / "predictor" / "gru.yaml")


@pytest.fixture(scope="module")
def small(settings):
    """A small network for short tests."""
    return replace(settings, gru_units=12, dense_units=10, training=replace(
        settings.training, batch_size=64, max_epochs=4, decisions_per_trajectory=100,
        learning_rate=0.01))


@pytest.fixture(scope="module")
def experiment(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml")


@pytest.fixture(scope="module")
def sets(experiment, settings):
    def join(ids):
        return training_data.TrajectorySet.join([training_data.measure_trajectory(
            experiment.radio, settings, experiment.scenario, i) for i in ids])
    return join(range(3)), join([100_000, 100_001])


def batch(settings, samples=5, steps=4, dtype=np.float64):
    rng = np.random.default_rng(3)
    network = Network.create(settings, rng, dtype)
    return (network, rng.normal(size=(samples, steps, 129)).astype(dtype),
            rng.uniform(0.01, 0.17, samples), rng.uniform(-125, -70, (samples, 64)),
            rng.integers(0, 64, samples))


def test_number_of_parameters(settings):
    """132,608 parameters for P1, as specified."""
    network = Network.create(settings, np.random.default_rng(0))
    assert sum(v.size for v in network.parameters.values()) == 132_608


def test_forward_step_by_step(small):
    """Every unit in turn, with the equations of a GRU."""
    network, history, horizon, _, _ = batch(small, samples=2, steps=3)
    p = {k: v.tolist() for k, v in network.parameters.items()}
    mean, log_variance = network.forward(history, horizon)

    def product(x, matrix, bias):
        return [sum(a * row[j] for a, row in zip(x, p[matrix], strict=True)) + p[bias][j]
                for j in range(len(p[bias]))]

    for s in range(2):
        h = [0.0] * 12
        for x in history[s].tolist():
            a, b = product(x, "input", "input_bias"), product(h, "state", "state_bias")
            r = [1 / (1 + exp(-a[i] - b[i])) for i in range(12)]
            z = [1 / (1 + exp(-a[12 + i] - b[12 + i])) for i in range(12)]
            n = [np.tanh(a[24 + i] + r[i] * b[24 + i]) for i in range(12)]
            h = [(1 - z[i]) * n[i] + z[i] * h[i] for i in range(12)]
        dense = [max(v, 0) for v in product([*h, horizon[s]], "dense", "dense_bias")]
        out = product(dense, "out", "out_bias")
        assert mean[s] == pytest.approx([-100 + 15 * v for v in out[:64]])
        assert log_variance[s] == pytest.approx(out[64:])


def test_loss_of_the_specification(small):
    network, _, _, target, best = batch(small)
    rng = np.random.default_rng(5)
    mean, log_variance = target + rng.normal(0, 4, target.shape), rng.uniform(-3, 7, target.shape)
    value, _, _ = network.loss(mean, log_variance, target, best)
    for s in range(len(mean)):
        std = [min(max(exp(v / 2), 0.5), 15) for v in log_variance[s]]
        first = sum((y - m) ** 2 / (2 * d * d) + log(d)
                    for y, m, d in zip(target[s], mean[s], std, strict=True)) / 64
        ranking = log(sum(exp(m - mean[s, best[s]]) for m in mean[s]))
        assert value[s] == pytest.approx(first + 0.1 * ranking)


def test_gradients(small):
    """Each parameter group against the slope of the loss, through all steps in time."""
    network, *data = batch(small)
    _, gradients = network.gradients(*data)
    rng = np.random.default_rng(4)
    step = 1e-5
    for name, values in network.parameters.items():
        for _ in range(12):
            i = tuple(rng.integers(0, n) for n in values.shape)
            old, slope = values[i], []
            for sign in (1, -1):
                values[i] = old + sign * step
                slope.append(network.gradients(*data)[0])
            values[i] = old
            assert gradients[name][i] == pytest.approx((slope[0] - slope[1]) / (2 * step),
                                                       rel=1e-4, abs=1e-8), name
        # The slope along a random direction contains every value of the group
        direction = rng.normal(size=values.shape)
        old, slope = values.copy(), []
        for sign in (1, -1):
            values[...] = old + sign * step * direction
            slope.append(network.gradients(*data)[0])
        values[...] = old
        assert (gradients[name] * direction).sum() == pytest.approx(
            (slope[0] - slope[1]) / (2 * step), rel=1e-4), name


def test_gradient_at_the_limits_of_the_deviation(small):
    """Outside of the limits, a deviation can move back, but not further away."""
    network = batch(small)[0]
    target = np.full((1, 64), -90.0)
    for log_variance, error, moves in ((-4, 0, False), (-4, 3, True), (8, 0, True),
                                       (8, 90, False)):
        _, _, d = network.loss(target + error, np.full((1, 64), float(log_variance)), target,
                               np.array([0]))
        assert (d != 0).all() == moves and (d != 0).any() == moves


def test_adam():
    """Three steps, calculated with the equations of the paper."""
    parameters = {"a": np.array([1.0, -2.0])}
    adam = Adam(parameters, 0.1)
    x, m, v = [1.0, -2.0], [0, 0], [0, 0]
    for step, g in enumerate(([0.5, 1e-9], [0.1, 2e-9], [-0.4, 1e-9]), 1):
        adam.update({"a": np.array(g)})
        for i in range(2):
            m[i] = 0.9 * m[i] + 0.1 * g[i]
            v[i] = 0.999 * v[i] + 0.001 * g[i] ** 2
            x[i] -= 0.1 * (m[i] / (1 - 0.9**step)) / ((v[i] / (1 - 0.999**step)) ** 0.5 + 1e-8)
        assert parameters["a"] == pytest.approx(x, rel=1e-10)


def test_start_of_the_network(settings):
    """A stated deviation of about 8 dB, and weights within their limits."""
    network = Network.create(settings, np.random.default_rng(0))
    p = network.parameters
    assert network.std(p["out_bias"][64:]) == pytest.approx(8)
    for name, inputs in (("input", 128), ("state_bias", 128), ("dense", 129), ("out", 128)):
        assert np.abs(p[name]).max() == pytest.approx(inputs**-0.5, rel=0.03)


def test_network_learns_a_batch(small):
    """The error on a few fixed samples becomes small, so the gradients lead downwards."""
    network, history, horizon, target, best = batch(small, samples=8, dtype=np.float32)
    adam = Adam(network.parameters, 0.01)
    first = network.gradients(history, horizon, target, best)[0]
    for _ in range(600):
        last, g = network.gradients(history, horizon, target, best)
        adam.update(g)
    mean, _ = network.forward(history, horizon)
    assert last < first - 1.5
    assert np.abs(mean - target).mean() < 3
    assert all(v.dtype == np.float32 for v in network.parameters.values())


def test_batches_contain_the_drawn_samples(sets, small):
    groups = {p: [] for p in (20, 40, 80, 160)}
    for s in sets[0].batches(small, np.random.default_rng(1), 100, 64):
        assert 1 <= len(s.best_beam) <= 64
        groups[s.period_ms].append(s)
    for s in sets[0].draw(small, np.random.default_rng(1), 100):
        own = groups[s.period_ms]
        for name in ("trajectory_id", "measured_slot", "horizon_s", "best_beam"):
            together = np.concatenate([getattr(o, name) for o in own])
            assert np.array_equal(np.sort(together), np.sort(getattr(s, name)))
        assert sum(len(o.history) for o in own) == len(s.history)


def test_training_repeats_from_its_seed(sets, small, experiment):
    """Done when: trains from a fixed seed."""
    a, b = (train(*sets, small, experiment.statistics, seed=1) for _ in range(2))
    other = train(*sets, small, experiment.statistics, seed=2)
    assert a.losses == b.losses and a.scale == b.scale != other.scale
    for name, value in a.network.parameters.items():
        assert np.array_equal(value, b.network.parameters[name])
    assert a.losses[-1][0] < a.losses[0][0]
    # The network of the best epoch is kept
    check = list(sets[1].batches(small, training.seeds.generator(0, "validation"), 100, 64))
    assert validation_loss(a.network, check) == pytest.approx(min(v for _, v in a.losses))
    assert a.losses[a.best_epoch - 1][1] == min(v for _, v in a.losses)


def test_reported_losses_are_means_over_samples(sets, small, experiment):
    """Without a change of the weights, both losses can be calculated again."""
    s = replace(small, training=replace(small.training, max_epochs=1, learning_rate=1e-30,
                                        decisions_per_trajectory=70))
    result = train(*sets, s, experiment.statistics, seed=1)
    for own, part, reported in ((sets[0], training.seeds.generator(1, "training/samples"), 0),
                                (sets[1], training.seeds.generator(0, "validation"), 1)):
        values = []
        for b in own.batches(s, part, 70, 64):
            mean, log_variance = result.network.forward(b.history, b.horizon_s)
            values += list(result.network.loss(mean, log_variance, b.target_dbm, b.best_beam)[0])
        assert len(values) == 70 * len(own.trajectory_id)
        assert result.losses[0][reported] == pytest.approx(np.mean(values), rel=1e-5)


@pytest.mark.parametrize("epochs", [1, 3])
def test_continued_training_gives_the_same_model(sets, small, experiment, tmp_path, epochs):
    """A power cut after some epochs changes nothing, down to the last bit."""
    path = tmp_path / "checkpoint.npz"
    whole = train(*sets, small, experiment.statistics, seed=1)
    part = replace(small, training=replace(small.training, max_epochs=epochs))
    train(*sets, part, experiment.statistics, seed=1, checkpoint=path)
    again = train(*sets, small, experiment.statistics, seed=1, checkpoint=path)
    assert again.losses == whole.losses and len(again.losses) == 4
    assert again.scale == whole.scale and again.best_epoch == whole.best_epoch
    for name, value in whole.network.parameters.items():
        assert np.array_equal(value, again.network.parameters[name])
    assert not list(tmp_path.glob("*.part"))


def test_no_epoch_is_added_after_the_end(sets, small, experiment, tmp_path, monkeypatch):
    values = iter([3, 9, 9, 1])
    monkeypatch.setattr(training, "validation_loss", lambda *_: next(values))
    s = replace(small, training=replace(small.training, patience=2, decisions_per_trajectory=2))
    for _ in range(2):  # stopped between the last epoch and the calibration
        result = train(*sets, s, experiment.statistics, 0, checkpoint=tmp_path / "c.npz")
        assert len(result.losses) == 3 and result.best_epoch == 1


def test_training_stops_without_progress(sets, small, experiment, monkeypatch):
    values = iter([5, 4, 4.5, 4, 3, 9, 9, 9, 1])
    monkeypatch.setattr(training, "validation_loss", lambda *_: next(values))
    s = replace(small, training=replace(small.training, max_epochs=9, patience=3,
                                        decisions_per_trajectory=2))
    result = train(*sets, s, experiment.statistics, seed=0)
    assert len(result.losses) == 8 and result.best_epoch == 5


def test_calibration(sets, small, experiment):
    """With the factor, the normalized error has a deviation of 1 (ML12)."""
    network = Network.create(small, np.random.default_rng(0))
    check = list(sets[1].batches(small, np.random.default_rng(0), 50, 64))
    scale = calibrate(network, check, experiment.statistics)
    normalized = []
    for s in check:
        mean, log_variance = network.forward(s.history, s.horizon_s)
        e = (mean - s.target_dbm) / (np.exp(log_variance / 2) * scale)
        normalized.append(e[s.target_dbm > -125])
    assert np.concatenate(normalized).std() == pytest.approx(1, abs=1e-4)


def test_predictor_uses_the_input_of_the_training(sets, small, experiment, tmp_path):
    """The forecast in operation is the one that was trained, for all periods."""
    network = Network.create(small, np.random.default_rng(0))
    save_weights(tmp_path / "gru.npz", network, 1.5, 3)
    data = sets[0]
    for period in (20, 160):
        radio = replace(experiment.radio, measurement=replace(experiment.radio.measurement,
                                                              period_ms=period))
        p = create(small, radio, tmp_path / "gru.npz")
        digest = hashlib.sha256((tmp_path / "gru.npz").read_bytes()).hexdigest()
        assert p.model_id == f"gru-{digest[:12]}-seed3"
        owner, target, k = data.decisions(radio)[:, :40]
        rsrp, mask, back = data.reports(small, period, owner, target - k)
        horizon = (k * 20 + 14) / 1000
        history = history_features(small, rsrp, mask, horizon[:, None] + back * 0.02)
        samples = data._samples(small, period, owner, target, k)
        assert np.array_equal(history, samples.history)
        mean, log_variance = network.forward(samples.history, samples.horizon_s)
        got_mean, got_std = p.predict(rsrp, mask, horizon)
        assert got_mean == pytest.approx(mean, abs=1e-3)
        assert got_std == pytest.approx(np.clip(1.5 * np.exp(log_variance / 2), 0.5, 15),
                                        rel=1e-4)
    s = study(data, small, radio, experiment.statistics, 7, tmp_path / "gru.npz")
    assert s.method == "gru" and 0 < s.mean_regret <= 1


def test_weights_are_checked(small, settings, tmp_path):
    network = Network.create(small, np.random.default_rng(0))
    save_weights(tmp_path / "a.npz", network, 1.0, 4)
    again, scale, seed = load_weights(tmp_path / "a.npz", small)
    assert scale == 1 and seed == 4 and all(np.array_equal(v, network.parameters[k])
                              for k, v in again.parameters.items())
    with pytest.raises(FileExistsError):
        save_weights(tmp_path / "a.npz", network, 1.0, 4)
    with pytest.raises(ValueError, match="fit"):
        load_weights(tmp_path / "a.npz", settings)
    save_weights(tmp_path / "b.npz", network, 0.0, 4)
    with pytest.raises(ValueError, match="calibration"):
        load_weights(tmp_path / "b.npz", small)
    network.parameters["dense"][0, 0] = np.nan
    save_weights(tmp_path / "c.npz", network, 1.0, 4)
    with pytest.raises(ValueError, match="finite"):
        load_weights(tmp_path / "c.npz", small)


@pytest.fixture
def arguments(tmp_path, configs, sets, small, monkeypatch):
    """Command with a small network and few trajectories."""
    for name, data in zip(("training", "validation"), sets, strict=True):
        data.save(tmp_path / f"{name}.npz")
    monkeypatch.setattr(training.config, "load_predictor", lambda _: small)
    return ["--seed", "0", "--reason", "test", "--configs", str(configs), "--data",
            str(tmp_path), "--results", str(tmp_path / "results")]


def test_command(tmp_path, arguments, small, sets, experiment, monkeypatch):
    """A stopped run is continued, and the log has one row for each start."""
    def stop(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(training, "calibrate", stop)
        with pytest.raises(KeyboardInterrupt):
            training.main(["run", *arguments])
    other = replace(small, ranking_weight=0.2)
    with monkeypatch.context() as m:
        m.setattr(training.config, "load_predictor", lambda _: other)
        with pytest.raises(ValueError, match="other code, settings, or data"):
            training.main(["run", *arguments, "--resume"])
    with pytest.raises(ValueError, match="other code, settings, or data"):
        training.main(["run", *arguments[2:], "--seed", "1", "--resume"])
    folder = tmp_path / "results" / "run"
    # Changed data is refused, and the stored checksums are those of the files
    original = (tmp_path / "validation.npz").read_bytes()
    sets[0].join([training_data.measure_trajectory(
        experiment.radio, small, experiment.scenario, i) for i in (100_000, 100_002)]
        ).save(tmp_path / "other.npz")
    (tmp_path / "other.npz").replace(tmp_path / "validation.npz")
    with pytest.raises(ValueError, match="other code, settings, or data"):
        training.main(["run", *arguments, "--resume"])
    (tmp_path / "validation.npz").write_bytes(original)
    stored = yaml.safe_load((folder / "run.yaml").read_text("utf-8"))["configuration"]["data"]
    assert stored == {name: hashlib.sha256((tmp_path / f"{name}.npz").read_bytes()).hexdigest()
                      for name in ("training", "validation")}

    training.main(["run", *arguments, "--resume"])
    result = yaml.safe_load((folder / "result.yaml").read_text("utf-8"))
    assert result["weights_sha256"] == hashlib.sha256((folder / "gru.npz").read_bytes()
                                                      ).hexdigest()
    assert len(result["validation_loss"]) == len(result["training_loss"]) == 4
    assert result["validation_loss"][result["best_epoch"] - 1] == min(result["validation_loss"])
    _, scale, seed = load_weights(folder / "gru.npz", small)
    assert yaml.safe_load((folder / "run.yaml").read_text("utf-8"))["configuration"]["seed"] == 0
    rows = (tmp_path / "results" / "training_log.md").read_text("utf-8").splitlines()
    assert result["calibration"] == scale and seed == 0
    assert len(rows) == 4 and rows[2].endswith("| stopped |") and "| 1.000 |" in rows[2]
    assert rows[3].endswith(f"| {scale:.3f} | finished |") and "| 0 | 4 (" in rows[3]
    with pytest.raises(FileExistsError, match="finished"):
        training.main(["run", *arguments, "--resume"])


def test_missing_values_in_the_weights(small, tmp_path):
    network = Network.create(small, np.random.default_rng(0))
    np.savez(tmp_path / "old.npz", calibration=1.0, **network.parameters)
    with pytest.raises(ValueError, match="no seed"):
        load_weights(tmp_path / "old.npz", small)


def test_training_stops_if_a_loss_is_not_a_number(sets, small, experiment, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(training, "validation_loss", lambda *_: float("nan"))
        with pytest.raises(FloatingPointError, match="validation loss"):
            train(*sets, small, experiment.statistics, seed=0)
    monkeypatch.setattr(Network, "gradients", lambda *_: (float("nan"), {}))
    with pytest.raises(FloatingPointError, match="epoch 1"):
        train(*sets, small, experiment.statistics, seed=0)


def test_command_refuses_wrong_input(tmp_path, arguments):
    with pytest.raises(SystemExit):
        training.main(["a", *arguments[2:], "--seed", "5"])  # not in the configuration
    (tmp_path / "validation.npz").write_bytes((tmp_path / "training.npz").read_bytes())
    with pytest.raises(ValueError, match="share a trajectory"):
        training.main(["a", *arguments])
    assert not (tmp_path / "results").exists()


def test_log_shows_the_best_epoch(tmp_path):
    result = training.Result(None, 1.25, [(3.0, 2.0), (2.5, 1.5), (2.0, 1.75)], 2)
    training.log_row(tmp_path / "log.md", "a", "0123456789abcdef", "x|y", "None", 4, result, "ok")
    row = (tmp_path / "log.md").read_text("utf-8").splitlines()[-1]
    assert "| a |" in row and "| 0123456789 | x/y | None | 4 | 3 (2) | 1.5000 | 1.250 | ok |" in row


def test_failed_runs_are_logged(tmp_path, arguments, monkeypatch):
    def fail(*_):
        raise FloatingPointError("the loss is not a number")

    monkeypatch.setattr(training, "train", fail)
    with pytest.raises(FloatingPointError):
        training.main(["first", *arguments])
    log_text = (tmp_path / "results" / "training_log.md").read_text("utf-8")
    assert log_text.splitlines()[-1].endswith("| failed |") and "| first |" in log_text
    with pytest.raises(FileExistsError):
        training.main(["first", *arguments])
