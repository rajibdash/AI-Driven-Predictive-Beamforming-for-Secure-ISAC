#!/usr/bin/env python3
# Author: Rajib Dash
"""Free antenna weights that balance secrecy against sensing (docs/papers/README.md).

The policies choose one of 64 fixed beams. This module calculates what an array with free
weights could reach at best, with several users, eavesdroppers, and sensing streams:

    minimize   - rho * (worst secrecy rate) + (1 - rho) * (mean relative sensing error)
               + penalty * (shortfall of the secrecy rate)^2
    subject to   total power of the weights <= 1

The weights W have one column per stream. The first columns carry the data of the users, and
the others only serve sensing. Every stream disturbs all receivers that it is not meant for.
The problem is not convex. It is solved with projected gradient steps of Barzilai-Borwein
length and a search that allows short rises (Birgin et al., 2000), from several starts.

If the channels are the true ones, the result is a reference that no policy can know in
advance. Samples of uncertain channels give weights for the mean over them.
"""
from dataclasses import dataclass

import numpy as np

from .. import config

CHECK_STEPS = 50       # steps between two checks of the gain
SMALLEST_STEP, LARGEST_STEP = 1e-12, 1e6
POWER_RANGE_DB = 40    # of a fixed beam, in steps of 1 dB
DECREASE = 1e-4        # share of the expected decrease that a step must reach


@dataclass(frozen=True, eq=False)
class Links:
    """Channels of all receivers and targets.

    |h^H w|^2 is the SNR of a receiver, and |t^H w|^2 the illumination of a target. It is 1
    if the full power points at the target.
    """

    users: np.ndarray          # samples x users x elements
    eavesdroppers: np.ndarray  # samples x eavesdroppers x elements
    targets: np.ndarray        # targets x elements
    echo_snr: np.ndarray       # of each target with full illumination, as a factor
    echo_limit: float          # echo SINR that clutter allows, as a factor
    max_rate: float            # of the highest MCS, bit/s/Hz

    def __post_init__(self):
        u, e, t = self.users, self.eavesdroppers, self.targets
        if u.ndim != 3 or e.ndim != 3 or t.ndim != 2 or 0 in u.shape or 0 in e.shape:
            raise ValueError("users and eavesdroppers need three dimensions, and targets two")
        if len(u) != len(e) or not u.shape[2] == e.shape[2] == t.shape[1]:
            raise ValueError("the channels must have the same samples and elements")
        if np.shape(self.echo_snr) != (len(t),):
            raise ValueError("each target needs one echo SNR")
        if not all(np.isfinite(v).all() for v in (u, e, t, self.echo_snr)):
            raise ValueError("a channel is not a finite number")
        if not (np.all(np.asarray(self.echo_snr) > 0) and self.echo_limit > 0
                and self.max_rate > 0):
            raise ValueError("echo SNR, echo limit, and highest rate must be above 0")


def _powers(channels, weights):
    """Amplitude of each stream at each receiver, and its power."""
    amplitude = channels.conj() @ weights
    return amplitude, amplitude.real**2 + amplitude.imag**2


def _rates(power, count):
    """Rate of the first streams at each receiver, and sums of power with and without them."""
    total = 1 + power.sum(axis=-1, keepdims=True)
    others = total - power[..., :count]
    return np.log2(total / others), total, others


def _differences(links: Links, weights):
    """Rate of each user minus the rate of each eavesdropper for the data of this user."""
    users = links.users.shape[1]
    if weights.shape[0] != links.users.shape[2] or weights.shape[1] < users:
        raise ValueError("the weights need one row per element, and one column per user")
    own, *_ = _rates(_powers(links.users, weights)[1], users)
    own = np.minimum(np.diagonal(own, axis1=1, axis2=2), links.max_rate)
    leaked, *_ = _rates(_powers(links.eavesdroppers, weights)[1], users)
    return own[:, None, :] - leaked  # samples x eavesdroppers x users


def worst_secrecy_rate(links: Links, weights):
    """Secrecy rate of the worst pair of user and eavesdropper, as the mean over the samples."""
    return float(np.maximum(_differences(links, weights).min(axis=(1, 2)), 0).mean())


def sensing_error(links: Links, weights):
    """Mean error bound of the targets, relative to full illumination of each one.

    The bounds of range, angle, and speed all fall with the square root of the echo SINR, so
    one factor holds for all of them. Clutter grows with the illumination and limits the SINR.
    """
    illumination = _powers(links.targets, weights)[1].sum(axis=1)
    return float(_relative_error(links, illumination).mean())


def _relative_error(links, illumination):
    with np.errstate(divide="ignore"):
        inverse = 1 / (links.echo_snr * illumination) + 1 / links.echo_limit
    return np.sqrt(inverse / (1 / links.echo_snr + 1 / links.echo_limit))


def objective(links: Links, weights, rho, settings: config.Weights):
    """Value to minimize and its gradient by the conjugate weights.

    The minimum over all pairs is replaced by a smooth one, which is at most
    ln(pairs) / sharpness lower.
    """
    users = links.users.shape[1]
    difference = _differences(links, weights)
    samples = len(difference)
    flat = -settings.sharpness * difference.reshape(samples, -1)
    top = flat.max(axis=1, keepdims=True)
    share = np.exp(flat - top)
    total_share = share.sum(axis=1, keepdims=True)
    secrecy = float(-(top + np.log(total_share)).mean() / settings.sharpness)
    shortfall = max(settings.min_rate - secrecy, 0)
    value = -rho * secrecy + settings.penalty * shortfall**2
    # Derivative by each difference of rates
    by_pair = ((share / total_share).reshape(difference.shape) / samples
               * (-rho - 2 * settings.penalty * shortfall))

    amplitude, power = _powers(links.users, weights)
    rate, total, others = _rates(power, users)
    # A user at the highest MCS gains nothing from more power
    useful = np.diagonal(rate, axis1=1, axis2=2) < links.max_rate
    by_rate = (by_pair.sum(axis=1) * useful)[:, :, None] * np.eye(users)
    gradient = _back(links.users, amplitude, by_rate, total, others)
    amplitude, power = _powers(links.eavesdroppers, weights)
    _, total, others = _rates(power, users)
    gradient += _back(links.eavesdroppers, amplitude, -by_pair, total, others)

    if rho < 1:  # with rho = 1, a target without any illumination must not matter
        amplitude, power = _powers(links.targets, weights)
        illumination = power.sum(axis=1)
        error = _relative_error(links, illumination)
        value += (1 - rho) * float(error.mean())
        if np.all(illumination > 0):
            slope = -1 / (2 * error * links.echo_snr * illumination**2
                          * (1 / links.echo_snr + 1 / links.echo_limit))
            gradient += links.targets.T @ (amplitude * (
                (1 - rho) * slope / len(slope))[:, None])
    return value, gradient


def _back(channels, amplitude, by_rate, total, others):
    """Gradient by the weights, from the derivative by the rate of each data stream."""
    count = by_rate.shape[2]
    # Every stream is in the total. Stream j is not in the disturbance of its own data
    by_power = np.repeat((by_rate * (1 / total - 1 / others)).sum(axis=2, keepdims=True),
                         amplitude.shape[2], axis=2)
    by_power[..., :count] += by_rate / others
    return np.einsum("srn,srj->nj", channels, amplitude * by_power / np.log(2))


def _limit_power(weights):
    """Nearest weights with a total power of at most 1."""
    return weights / max(np.linalg.norm(weights), 1)


def leakage_start(links: Links):
    """Weights with the highest ratio of (1 + user power) to (1 + leaked power), per user.

    Each ratio is a generalized eigenvalue. For one user, one eavesdropper, one sample, and no
    MCS limit, its logarithm is the secrecy rate, so these weights are then the best ones.
    """
    samples, users, elements = links.users.shape
    share = 1 / users  # of the power
    channels = np.concatenate([links.users, links.eavesdroppers], axis=1)

    def received(rows):
        """1 + power, as a matrix between the weights of one stream."""
        return np.eye(elements) + share / samples * rows.T @ rows.conj()

    columns = []
    for k in range(users):
        leaked = received(np.delete(channels, k, axis=1).reshape(-1, elements))
        # With L L^H = leaked and v = L^H w, the ratio becomes an ordinary eigenvalue
        root = np.linalg.inv(np.linalg.cholesky(leaked))
        _, vectors = np.linalg.eigh(root @ received(links.users[:, k]) @ root.conj().T)
        column = root.conj().T @ vectors[:, -1]
        columns.append(column / np.linalg.norm(column))
    return np.stack(columns, axis=1) * np.sqrt(share)


def _starts(links: Links, streams, beams):
    """Different weights to start from, as the result depends on the start."""
    users, elements = links.users.shape[1:]
    secure = np.zeros((elements, streams), complex)
    secure[:, :users] = leakage_start(links)
    matched = np.zeros_like(secure)
    strongest = links.users.mean(axis=0).T
    matched[:, :users] = strongest / np.maximum(np.linalg.norm(strongest, axis=0), 1e-30)
    sensing = np.zeros_like(secure)
    if len(links.targets):
        sensing[:, -1] = links.targets.sum(axis=0)
        sensing /= np.linalg.norm(sensing)
    fixed = []
    if beams is not None:
        power = (np.abs(links.users.conj() @ beams)**2).mean(axis=0)
        choice = np.zeros_like(secure)
        choice[:, :users] = beams[:, power.argmax(axis=1)]
        fixed = [choice]
    for base in (secure, matched, *fixed):
        base = base / np.linalg.norm(base)
        for part in (0.05, 0.5):
            yield _limit_power(np.sqrt(1 - part) * base + np.sqrt(part) * sensing)
        yield base
        # With far too much power, a step can end at no power, where all gradients are zero.
        # This start has only the power that the strongest user needs for the highest MCS
        received = (np.abs(links.users.conj() @ base)**2).sum(axis=2).max()
        enough = 2 ** links.max_rate - 1 if links.max_rate < 100 else np.inf
        if received > enough:
            yield base * np.sqrt(enough / received)


def _descend(links, weights, rho, settings):
    """Projected gradient steps from one start."""
    value, gradient = objective(links, weights, rho, settings)
    best_value, best = value, weights
    recent = [value]
    length = 1 / max(np.linalg.norm(gradient), SMALLEST_STEP)
    checked = value
    for step in range(1, settings.max_steps + 1):
        direction = _limit_power(weights - length * gradient) - weights
        slope = 2 * np.vdot(gradient, direction).real
        if slope > -SMALLEST_STEP:
            break  # no allowed direction improves the value
        part = 1.0
        while True:
            new = weights + part * direction
            new_value, new_gradient = objective(links, new, rho, settings)
            if new_value <= max(recent) + DECREASE * part * slope or part < SMALLEST_STEP:
                break
            part /= 2
        if part < SMALLEST_STEP:
            break
        moved, turned = new - weights, new_gradient - gradient
        curvature = np.vdot(moved, turned).real
        length = LARGEST_STEP if curvature <= 0 else float(np.clip(
            np.vdot(moved, moved).real / curvature, SMALLEST_STEP, LARGEST_STEP))
        weights, value, gradient = new, new_value, new_gradient
        recent = [*recent, value][-settings.memory:]
        if value < best_value:
            best_value, best = value, weights
        if step % CHECK_STEPS == 0:
            if checked - best_value < settings.tolerance:
                break
            checked = best_value
    return best_value, best


def optimize(links: Links, rho, settings: config.Weights, sensing_streams=0, beams=None):
    """Best weights found, with the shape elements x (users + sensing streams).

    rho from 0 to 1 is the weight of secrecy against sensing. beams has fixed beams in its
    columns, and adds the strongest one of each user as a start.
    """
    if not 0 <= rho <= 1:
        raise ValueError("rho must be from 0 to 1")
    if rho < 1 and not len(links.targets):
        raise ValueError("sensing needs a target")
    if sensing_streams < 0:
        raise ValueError("the number of sensing streams must not be negative")
    streams = links.users.shape[1] + sensing_streams
    found = []
    for start in _starts(links, streams, beams):
        if np.isfinite(objective(links, start, rho, settings)[0]):
            found.append(_descend(links, start, rho, settings))
    return min(found, key=lambda f: f[0])[1]


def best_beam(links: Links, rho, settings: config.Weights, beams):
    """Fixed beam and power with the lowest objective for one user, as weights.

    beams has one beam in each column. Less power can be better, as it also reaches the
    eavesdropper.
    """
    if links.users.shape[1] != 1:
        raise ValueError("an analog antenna sends one beam, to one user")
    choices = [np.sqrt(power) * beams[:, [b]] for b in range(beams.shape[1])
               for power in 10 ** (-np.arange(POWER_RANGE_DB + 1) / 10)]
    return min(choices, key=lambda w: objective(links, w, rho, settings)[0])
